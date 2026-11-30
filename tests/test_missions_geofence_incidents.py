"""F-08, AT-02 nhiệm vụ an ninh – quốc phòng; AT-07 vượt rào địa lý; F-09 báo cáo sự cố."""
from __future__ import annotations

import datetime as dt
import uuid

import jwt
import pytest

from b1.identity.roles import Role
from tests.conftest import make_sample
from tests.test_stop_ladder import CONF, airborne, now, tel


@pytest.fixture
def head(make_user, put_on_duty):
    uid, h = make_user(Role.CORRIDOR_HEAD)
    put_on_duty(uid)
    return h


def _booked(app, f):
    """Gắn một yêu cầu bay, khung đã xếp vào chuyến (như kỳ xếp lịch đã chạy)."""
    from b1.scheduling.models import FlightRequest, RequestItem
    fl = app.state.operations.flight(f["fid"])
    with app.state.sessionmaker() as s:
        r = FlightRequest(queue_no=f"HL-T-{uuid.uuid4().hex[:8]}", queue_at=now(), provisional=False, customer_id=fl["customer_id"],
                          customer_tier="B", aircraft_id=uuid.uuid4(), uas_id=fl["uas_id"], pilot_id=uuid.uuid4(), priority_group=3,
                          block_ids=fl["block_ids"], status="scheduled")
        s.add(r)
        s.flush()
        s.add(RequestItem(request_id=r.id, day=fl["starts_at"].date(), slot=0, starts_at=fl["starts_at"], ends_at=fl["ends_at"],
                          status="scheduled", flight_id=f["fid"]))
        s.commit()
        return r.id


def _scheduled(app, client, onboard, start_in_min=90):
    o = onboard()
    uas = client.get(f"/v1/registry/aircraft/{o['aircraft_id']}", headers=o["customer"]).json()["uas_id"]
    st = now() + dt.timedelta(minutes=start_in_min)
    fid = app.state.operations.create_flight(request_ref=f"HL-T-{uuid.uuid4().hex[:6]}", uas_id=uas, customer_id=uuid.UUID(o["customer_id"]),
                                             starts_at=st, ends_at=st + dt.timedelta(minutes=30), block_ids=["block-1"], bvlos=True)
    return {"fid": fid, "uas": uas, "o": o}


def test_mission_cancels_schedule_lands_airborne_and_blocks_scheduling(client, app, flying, onboard, head, make_user):
    flying_now, cleared, later = flying(), flying(), _scheduled(app, client, onboard)
    airborne(client, app, flying_now)
    rid = _booked(app, later)
    end = now() + dt.timedelta(hours=3)
    body = {"request_reference": "CV-BQP/123/KH", "requesting_agency": "Bộ Chỉ huy quân sự tỉnh", "block_ids": ["block-1"],
            "ends_at": end.isoformat()}
    _, dso = make_user(Role.DUTY_SAFETY_OFFICER)
    assert client.post("/v1/missions", headers=dso, json=body).status_code == 403  # chỉ Trưởng bộ phận
    assert client.post("/v1/missions", headers=make_user(Role.REGULATOR)[1], json=body).status_code == 403
    r = client.post("/v1/missions", headers=head, json=body)
    assert r.status_code == 201, r.text
    m = r.json()
    gone = {c["flight_id"] for c in m["cancelled_flights"]}
    assert {str(cleared["fid"]), str(later["fid"])} <= gone and str(flying_now["fid"]) not in gone
    assert app.state.operations.flight(later["fid"])["state"] == "cancelled"
    # Yêu cầu bị huỷ được quyền đặt lại tới hết nhiệm vụ + 7 ngày, khách được báo.
    from b1.scheduling.models import FlightRequest, RequestItem
    with app.state.sessionmaker() as s:
        req = s.get(FlightRequest, rid)
        item = s.query(RequestItem).filter_by(request_id=rid).one()
        assert item.status == "cancelled" and item.last_reason == "MISSION"
        assert req.rebook_right_until >= end + dt.timedelta(days=7) - dt.timedelta(seconds=1)
    notes = client.get("/v1/notifications", headers=later["o"]["customer"]).json()["items"]
    assert any(n["kind"] == "mission_cancelled" for n in notes)
    # Chuyến đang bay nhận lệnh hạ cánh qua lệnh dừng khối của nhiệm vụ.
    [sid] = m["stop_order_ids"]
    stop = client.get(f"/v1/stops/{sid}", headers=head).json()
    assert stop["level"] == 2 and stop["action"] == "LAND" and stop["mission_id"] == m["id"]
    assert str(flying_now["fid"]) in {c["flight_id"] for c in stop["commands"]}
    items = client.get(f"/telemetry/v1/flights/{flying_now['fid']}/commands", headers=flying_now["tel"]).json()["items"]
    assert items[0]["command"] == "LAND" and "Nhiệm vụ" in items[0]["reason"]
    # Chế độ phục vụ nhiệm vụ: xếp lịch mới trong vùng và khung giờ bị chặn.
    assert app.state.control.mission_conflict(["block-1"], now() + dt.timedelta(hours=1), now() + dt.timedelta(hours=2)) == m["ref"]
    assert app.state.control.mission_conflict(["block-3"], now(), end) is None
    # Lệnh dừng của nhiệm vụ không gỡ riêng được; kết thúc nhiệm vụ cần xác nhận.
    assert client.post(f"/v1/stops/{sid}/lift", headers=head, json=CONF).status_code == 409
    inc = [x for x in app.state.incidents.list() if x["kind"] == "mission" and m["ref"] in x["title"]]
    assert len(inc) == 1 and inc[0]["draft_after_s"] < 300
    r = client.post(f"/v1/missions/{m['id']}/end", headers=head, json=CONF)
    assert r.status_code == 200 and r.json()["state"] == "ended"
    assert client.get(f"/v1/stops/{sid}", headers=head).json()["state"] == "lifted"
    assert app.state.control.mission_conflict(["block-1"], now(), end) is None


def test_geofence_warn_then_breach_auto_land_once(client, app, flying, make_user):
    f = flying()
    airborne(client, app, f)
    tel(client, f, km=3.0, offset=2850.0)
    assert app.state.monitor.is_open(f["fid"], "GEOFENCE_NEAR")
    tel(client, f, km=3.0, offset=3030.0)
    [b] = app.state.monitor.alerts(flight_id=f["fid"], kind="BOUNDARY", open_only=True)
    assert 20 < b["data"]["outside_m"] < 40
    assert not app.state.monitor.is_open(f["fid"], "GEOFENCE_NEAR")
    cmds = app.state.commands.list(flight_id=f["fid"])
    assert len(cmds) == 1 and cmds[0]["kind"] == "LAND" and cmds[0]["source"] == "geofence" and cmds[0]["issued_by"] is None
    tel(client, f, km=3.0, offset=3040.0)
    assert len(app.state.commands.list(flight_id=f["fid"])) == 1  # không gửi lại
    inc = [x for x in app.state.incidents.list() if x["kind"] == "geofence" and str(f["fid"]) in x["flight_ids"]]
    assert len(inc) == 1
    # Phương tiện tự quay về (rào trên phương tiện): B1 không gửi lệnh
    g = flying()
    airborne(client, app, g)
    tel(client, g, km=4.0, offset=3020.0, flightMode={"mode": "RTL", "autonomy": "automatic"})
    assert app.state.monitor.is_open(g["fid"], "BOUNDARY") and app.state.commands.list(flight_id=g["fid"]) == []


def test_no_geofence_warning_at_edge_between_two_active_blocks(client, app, flying, live_block2):
    f = flying(block_ids=("block-1", "block-2"))
    airborne(client, app, f, km=14.70)  # sát ranh khối 1 – khối 2, cả hai đang kích hoạt
    assert not app.state.monitor.is_open(f["fid"], "GEOFENCE_NEAR")
    g = flying()  # chỉ khối 1: cùng chỗ là sắp chạm ranh
    airborne(client, app, g, km=14.70)
    assert app.state.monitor.is_open(g["fid"], "GEOFENCE_NEAR")


def test_incident_draft_sign_and_due_reminder(client, app, flying, make_user, monkeypatch):
    f = flying()
    airborne(client, app, f)
    _, dso = make_user(Role.DUTY_SAFETY_OFFICER)
    stop = client.post("/v1/stops", headers=dso, json={"level": 1, "action": "LAND", "reason": "sự cố thử", "flight_id": str(f["fid"])}).json()
    [x] = [i for i in app.state.incidents.list() if stop["ref"] in i["title"]]
    assert x["state"] == "draft" and x["draft_after_s"] < 300
    d = client.get(f"/v1/incidents/{x['id']}", headers=make_user(Role.REGULATOR)[1]).json()  # cơ quan quản lý đọc được
    assert d["draft"]["commands"][0]["kind"] == "LAND" and d["draft"]["measurement_limits"] and d["draft"]["timeline"]
    assert client.get(f"/v1/incidents/{x['id']}", headers=f["o"]["customer"]).status_code == 403
    # Nhắc hạn: còn dưới 2 phút thì cảnh báo, quá hạn thì nguy cấp
    monkeypatch.setattr(app.state.settings, "incident_remind_before_s", 10_000.0)
    app.state.incidents.tick()
    assert app.state.monitor.is_open(None, "INCIDENT_REPORT_DUE", x["ref"])
    # Ký: phải đăng nhập lại gần đây
    _, stale = make_user(Role.DUTY_SAFETY_OFFICER, auth_time=int(now().timestamp()) - 3600)
    body = {"narrative": "Phương tiện được lệnh hạ cánh, đã hạ cánh an toàn tại Km 2.", "confirm": True}
    assert client.post(f"/v1/incidents/{x['id']}/sign", headers=stale, json=body).status_code == 409
    assert client.post(f"/v1/incidents/{x['id']}/sign", headers=f["o"]["customer"], json=body).status_code == 403
    r = client.post(f"/v1/incidents/{x['id']}/sign", headers=dso, json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["state"] == "submitted" and out["record"]["late"] is False and out["signed_after_s"] < 600
    jwks = client.get("/v1/signing-keys").json()
    claims = jwt.decode(out["signature"], jwt.PyJWK(jwks["keys"][0]).key, algorithms=["ES256"])
    assert claims["sha256"] == out["record_sha256"] and claims["record"]["narrative"] == body["narrative"]
    assert not app.state.monitor.is_open(None, "INCIDENT_REPORT_DUE", x["ref"])
    assert client.post(f"/v1/incidents/{x['id']}/sign", headers=dso, json=body).status_code == 409
    # Người trực ghi sự cố thủ công
    r = client.post("/v1/incidents", headers=dso, json={"title": "Chim va vào phương tiện", "flight_ids": [str(f["fid"])]})
    assert r.status_code == 201 and r.json()["kind"] == "manual" and r.json()["draft"]["flights"][0]["flight_id"] == str(f["fid"])


def test_suspended_flight_is_not_closable_blocker(client, app, flying, make_user):
    """Chuyến bị rút cho phép không chặn đóng khối (chỉ chuyến đã cho phép, đang bay mới chặn)."""
    f = flying()
    _, dso = make_user(Role.DUTY_SAFETY_OFFICER)
    client.post("/v1/stops", headers=dso, json={"level": 1, "action": "LAND", "reason": "rút cho phép", "flight_id": str(f["fid"])})
    fl = app.state.operations.flight(f["fid"])
    assert fl["state"] == "suspended"
    assert f["fid"] not in app.state.operations.busy_in_block("block-1", fl["starts_at"], fl["ends_at"])
    s = make_sample(f["fid"], f["uas"], now())
    assert client.post(f"/telemetry/v1/flights/{f['fid']}/samples", headers=f["tel"], json={"samples": [s]}).status_code == 202
    assert app.state.monitor.is_open(f["fid"], "TAKEOFF_WHILE_STOPPED")
    assert app.state.operations.flight(f["fid"])["state"] == "suspended"


def test_mission_over_two_blocks_one_command_no_duplicate_stops(client, app, flying, head, live_block2):
    """Chuyến qua cả hai khối của nhiệm vụ nhận một lệnh hạ cánh; vòng định kỳ chạy cùng lúc không ra lệnh dừng lần hai."""
    import threading
    f = flying(block_ids=("block-1", "block-2"))
    airborne(client, app, f, km=14.70)
    stop = threading.Event()

    def ticker():
        while not stop.is_set():
            app.state.control.tick()

    th = threading.Thread(target=ticker)
    th.start()
    try:
        r = client.post("/v1/missions", headers=head, json={"request_reference": "CV-T/2", "requesting_agency": "Công an tỉnh",
                                                           "block_ids": ["block-1", "block-2"],
                                                           "ends_at": (now() + dt.timedelta(hours=1)).isoformat()})
    finally:
        stop.set()
        th.join()
    assert r.status_code == 201, r.text
    m = r.json()
    mine = [x for x in app.state.control.stops() if x["mission_id"] == m["id"]]
    assert sorted(x["id"] for x in mine) == sorted(m["stop_order_ids"]) and len(mine) == 2
    cmds = app.state.commands.list(flight_id=f["fid"])
    assert len(cmds) == 1 and cmds[0]["kind"] == "LAND" and cmds[0]["state"] != "superseded"
    assert client.post(f"/v1/missions/{m['id']}/end", headers=head, json=CONF).status_code == 200
    assert all(app.state.control.stop(uuid.UUID(s))["state"] == "lifted" for s in m["stop_order_ids"])
