"""Network Remote ID F3411-22a (bước 8e): B1 là bên cung cấp Remote ID cho chuyến hành lang.

DSS giả (FakeRidDss) cấp phiên bản ISA và trả bên hiển thị đã đăng ký; bài chạy với DSS thật (`test_live_isa`) chỉ chạy khi đặt
B1_TEST_DSS_URL như `tests/test_uss.py::test_live_dss`.
"""
from __future__ import annotations

import datetime as dt
import os
import time
import uuid

import pytest

from b1.rid.service import NEAR_RT_S, RidError, RidService, accuracy_h, diagonal_km, parse_view
from b1.uss.dss import DssError
from b1.uss.service import UssService
from tests.test_uss import FakeAirspace, FakeAudit, FakeMonitor, FakeOps, uss, uss_api  # noqa: F401  (fixture)

NOW = dt.datetime.now(dt.timezone.utc)


class FakeRidDss:
    def __init__(self):
        self.isas: dict[str, dict] = {}
        self.calls: list[tuple] = []
        self.posts: list[tuple] = []
        self.subscribers = [{"url": "http://dp.test/rid/v2", "subscriptions": [{"subscription_id": "s1", "notification_index": 3}]}]
        self.fail_next: DssError | None = None

    def put_isa(self, isa_id, extents, uss_base_url, version=None):
        self.calls.append(("put", isa_id, extents, version))
        if self.fail_next:
            e, self.fail_next = self.fail_next, None
            raise e
        cur = self.isas.get(isa_id)
        if (cur is None) != (version is None) or (cur and cur["version"] != version):
            raise DssError(409, "phiên bản không khớp")
        isa = {"id": isa_id, "version": f"v{len(self.calls)}", "uss_base_url": uss_base_url, "owner": "uss_b1",
               "time_end": extents["time_end"]}
        self.isas[isa_id] = isa
        return {"service_area": isa, "subscribers": self.subscribers}

    def delete_isa(self, isa_id, version):
        self.calls.append(("delete", isa_id, version))
        cur = self.isas.get(isa_id)
        if cur is None:
            raise DssError(404, "không có")
        if cur["version"] != version:
            raise DssError(409, "phiên bản không khớp")
        del self.isas[isa_id]
        return {"service_area": cur, "subscribers": self.subscribers}

    def search_isas(self, area):
        self.calls.append(("search", area))
        return [dict(x) for x in self.isas.values()]

    def uss_post(self, base, path, body, scope=None):
        self.posts.append((base, path, body, scope))
        return 204


class FakeRegistry:
    def rid_identity(self, uas_id):
        return {"registration_id": "VN-UAV-0001", "operator_id": "OP-123"} if uas_id == "1596F1234567" else None


@pytest.fixture
def rid(app):
    from b1.config import Settings

    s = Settings(database_url="postgresql://x/x", uss_enabled=True, uss_base_url="http://b1.test", terrain_elev_m=25,
                 geoid_undulation_m=0, rid_min_interval_s=0.2)
    ops, mon = FakeOps(), FakeMonitor()
    dss = FakeRidDss()
    uss = UssService(app.state.sessionmaker, s, operations=ops, airspace=FakeAirspace(), audit=FakeAudit(), monitor=mon, dss=dss)
    return RidService(app.state.sessionmaker, s, operations=ops, airspace=FakeAirspace(), registry=FakeRegistry(), audit=FakeAudit(),
                      uss=uss, monitor=mon)


def _flight(rid: RidService, state="cleared", blocks=("A",)):
    fid = uuid.uuid4()
    rid.operations.flights[fid] = {"id": fid, "state": state, "block_ids": list(blocks), "starts_at": NOW,
                                   "ends_at": NOW + dt.timedelta(minutes=30), "uas_id": "1596F1234567", "request_ref": "HL-1"}
    return fid


def _row(t: dt.datetime, lat=21.595, lon=105.825, **kw):
    return {"t_source": t, "uas_id": "1596F1234567", "lat": lat, "lon": lon, "alt_amsl": 145.0, "alt_agl": 120.0, "ground_speed": 12.0, "track": 90.0,
            "vertical_speed": 0.5, "armed": True, "hdop": 0.6, "fix_type": "3d", **kw}


def test_helpers():
    assert parse_view("21.6,105.83,21.59,105.82") == (21.59, 105.82, 21.6, 105.83)
    for bad in ("1,2,3", "a,b,c,d", "91,0,0,0", "nan,0,0,0"):
        with pytest.raises(ValueError):
            parse_view(bad)
    assert diagonal_km((21.59, 105.82, 21.6, 105.83)) == pytest.approx(1.48, abs=0.05)
    assert accuracy_h(0.5, "3d") == "HA3m" and accuracy_h(0.6, "rtk_fixed") == "HA10m"
    assert accuracy_h(None, "3d") == "HAUnknown" and accuracy_h(1.0, "2d") == "HAUnknown"


def test_isa_lifecycle_per_block_with_notifications(rid):
    fid = _flight(rid, blocks=("A", "B"))
    done = rid.sync(NOW)
    assert done["created"] == 2
    assert len(rid.dss.isas) == 2
    put = [c for c in rid.dss.calls if c[0] == "put"][0]
    ext = put[2]
    assert ext["volume"]["altitude_upper"] == {"value": 145.0, "reference": "W84", "units": "M"}   # 120 AGL + địa hình 25
    assert len(ext["volume"]["outline_polygon"]["vertices"]) == 4
    assert dt.datetime.fromisoformat(ext["time_end"]["value"].replace("Z", "+00:00")) >= NOW + dt.timedelta(minutes=30)
    isa = next(iter(rid.dss.isas.values()))
    assert isa["uss_base_url"] == "http://b1.test/rid/v2"
    # thông báo bên hiển thị đã đăng ký, có service_area và subscriptions
    base, path, body, scope = rid.dss.posts[0]
    assert base == "http://dp.test/rid/v2" and path.startswith("/uss/identification_service_areas/")
    assert body["service_area"]["version"] and body["subscriptions"][0]["subscription_id"] == "s1" and scope == "rid.service_provider"
    # chưa gần hết hạn: không gửi lại
    n = len(rid.dss.calls)
    assert rid.sync(NOW + dt.timedelta(minutes=5)) == {"created": 0, "extended": 0, "deleted": 0, "errors": 0}
    assert len(rid.dss.calls) == n
    # quá giờ kết thúc: kéo dài
    assert rid.sync(NOW + dt.timedelta(minutes=50))["extended"] == 2
    # hạ cánh, điểm cuối mới hơn 60 giây: giữ; cũ hơn: xoá và báo bên hiển thị (không có service_area)
    rid.observe({"id": fid, "uas_id": "1596F1234567"}, _row(dt.datetime.now(dt.timezone.utc)))
    rid.operations.flights[fid]["state"] = "landed"
    assert rid.sync(NOW)["deleted"] == 0
    rid.tracks[fid].states[-1]["_t"] -= 61
    assert rid.sync(NOW)["deleted"] == 2
    assert not rid.dss.isas
    assert "service_area" not in rid.dss.posts[-1][2]


def test_orphan_isas_of_b1_are_removed(rid):
    """ISA mang địa chỉ B1 mà CSDL không biết (khôi phục CSDL cũ) bị xoá; ISA đang dùng và ISA của bên khác giữ nguyên."""
    _flight(rid)
    rid.sync(NOW)
    mine = next(iter(rid.dss.isas))
    rid.dss.isas["orphan"] = {"id": "orphan", "version": "v9", "uss_base_url": "http://b1.test/rid/v2"}
    rid.dss.isas["other"] = {"id": "other", "version": "v1", "uss_base_url": "http://uss2.test/rid/v2"}
    assert rid.remove_orphans() == 1
    assert set(rid.dss.isas) == {mine, "other"}
    assert "service_area" not in rid.dss.posts[-1][2]


def test_isa_dss_error_retried(rid):
    _flight(rid)
    rid.dss.fail_next = DssError(500, "lỗi")
    assert rid.sync(NOW)["errors"] == 1
    assert rid.sync(NOW)["created"] == 1


def test_flights_and_details_from_telemetry(rid):
    fid = _flight(rid, state="airborne")
    t = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=10)
    flight = {"id": fid, "request_ref": "HL-1"}   # như giám sát chuyển: UAS ID nằm trong mẫu telemetry
    for i in range(50):   # 5 Hz telemetry, giữ tối đa 5 điểm/giây
        rid.observe(flight, _row(t + dt.timedelta(seconds=i * 0.2), lon=105.821 + i * 0.0001))
    rid.observe(flight, _row(t + dt.timedelta(seconds=9.85), lon=105.9))   # cách điểm trước dưới 0,2 s: bỏ
    assert len(rid.tracks[fid].states) == 50
    view = "21.59,105.82,21.60,105.83"
    out = rid.flights(view, recent_s=5)
    f = out["flights"][0]
    st = f["current_state"]
    assert f["id"] == str(uuid.uuid5(uuid.UUID("6f1d0c1e-8a5b-4b8e-9a37-2f1b6d1e7a01"), str(fid)))
    assert st["position"]["lng"] == pytest.approx(105.821 + 49 * 0.0001)
    assert st["position"]["alt"] == 145.0 and st["position"]["height"] == {"distance": 120.0, "reference": "GroundLevel"}
    assert st["operational_status"] == "Airborne" and st["speed"] == 12.0 and st["track"] == 90.0
    assert st["timestamp"]["format"] == "RFC3339" and not any(k.startswith("_") for k in st)
    assert 20 <= len(f["recent_positions"]) <= 26
    det = rid.flight_details(f["id"])["details"]
    assert det["uas_id"] == {"serial_number": "1596F1234567", "registration_id": "VN-UAV-0001", "utm_id": f["id"]}
    assert det["operator_id"] == "OP-123"
    assert rid.flight_details("khong-co") is None
    # ngoài khung nhìn, khung nhìn quá lớn, tham số sai
    assert rid.flights("21.0,105.0,21.01,105.01")["flights"] == []
    with pytest.raises(RidError) as e:
        rid.flights("21.5,105.8,21.6,105.9")
    assert e.value.status == 413
    with pytest.raises(RidError) as e:
        rid.flights(view, recent_s=61)
    assert e.value.status == 400


def test_disconnected_flight_shows_last_position_for_60s(rid):
    fid = _flight(rid, state="airborne")
    flight = {"id": fid, "uas_id": "x"}
    t = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=30)
    rid.observe(flight, _row(t))
    f = rid.flights("21.59,105.82,21.60,105.83")["flights"][0]
    assert f["current_state"]["timestamp"]["value"].startswith(t.strftime("%Y-%m-%dT%H:%M:%S"))
    rid.tracks[fid].states[-1]["_t"] -= NEAR_RT_S
    assert rid.flights("21.59,105.82,21.60,105.83")["flights"] == []


def test_slow_update_raises_rid_slow(rid):
    fid = _flight(rid, state="airborne")
    rid.operations.flights[fid]["state"] = "airborne"
    flight = {"id": fid, "uas_id": "x"}
    now = time.time()
    for i in range(15):   # một điểm mỗi 3 giây: 0,33 Hz
        if i % 3 == 0:
            rid.observe(flight, _row(dt.datetime.fromtimestamp(now - 15 + i, dt.timezone.utc)))
    rid.check_rates(now)
    assert (fid, "RID_SLOW", {}) in rid.monitor.raised
    assert rid.user_notifications and "1 Hz" in rid.user_notifications[-1]["message"]
    for i in range(14):
        rid.observe(flight, _row(dt.datetime.fromtimestamp(now + 1 + i, dt.timezone.utc)))
    rid.check_rates(now + 15)
    assert (fid, "RID_SLOW") in rid.monitor.resolved
    assert RidService.slow_windows([now + i for i in range(30)]) == []
    assert not RidService.live_slow([now - 5], now)   # mới bắt đầu: chưa xét


def _test_flight(t0: float, n=20, hz=1.0, lat=21.595, lng=105.825, missing=False):
    tel = []
    for i in range(n):
        t = dt.datetime.fromtimestamp(t0 + i / hz, dt.timezone.utc).isoformat().replace("+00:00", "Z")
        s = {"timestamp": t, "timestamp_accuracy": 0.1, "operational_status": "Airborne",
             "position": {"lat": lat, "lng": lng + i * 0.0001, "alt": 150.0, "accuracy_h": "HA3m", "accuracy_v": "VA3m",
                          "extrapolated": False},
             "track": 90, "speed": 10, "speed_accuracy": "SA1mps", "vertical_speed": 0, "height": {"distance": 50, "reference": "TakeoffLocation"}}
        if missing and i == 3:
            del s["speed"]
        tel.append(s)
    eff = dt.datetime.fromtimestamp(t0 - 60, dt.timezone.utc).isoformat()
    return {"injection_id": str(uuid.uuid4()), "aircraft_type": "Helicopter", "telemetry": tel,
            "details_responses": [{"effective_after": eff, "details": {"id": "flt-1", "serial_number": "SN1", "operator_id": "op",
                                                                       "operator_location": {"lat": 21.59, "lng": 105.82},
                                                                       "operator_altitude": {"altitude": 10, "altitude_type": "Takeoff"}}}]}


def test_injection_lifecycle(rid):
    t0 = time.time() - 10
    body = {"requested_flights": [_test_flight(t0, missing=True)]}
    code, out = rid.create_test("t1", body)
    assert code == 200 and out["version"] and out["injected_flights"] == body["requested_flights"]
    assert rid.create_test("t1", body)[1]["version"] == out["version"]          # lặp lại: cùng phản hồi
    put = rid.dss.calls[0]
    assert put[2]["volume"]["altitude_upper"]["value"] == 3048.0 and put[2]["time_start"]
    f = rid.flights("21.59,105.82,21.60,105.83")["flights"]
    assert len(f) == 1 and f[0]["id"] == "flt-1" and f[0]["simulated"] is True and f[0]["aircraft_type"] == "Helicopter"
    assert f[0]["current_state"]["position"]["height"]["reference"] == "TakeoffLocation"
    assert f[0]["current_state"]["position"]["lng"] == pytest.approx(105.825 + 10 * 0.0001)   # chỉ điểm đã tới giờ
    det = rid.flight_details("flt-1")["details"]
    assert det["uas_id"]["serial_number"] == "SN1" and det["operator_location"]["altitude_type"] == "Takeoff"
    msgs = [n["message"] for n in rid.notifications(dt.datetime.fromtimestamp(t0 - 100, dt.timezone.utc), None)]
    assert any("missing field speed" in m for m in msgs)
    with pytest.raises(RidError) as e:
        rid.delete_test("t1", "sai")
    assert e.value.status == 404
    assert rid.delete_test("t1", out["version"])["version"] == out["version"]
    assert not rid.dss.isas and rid.flights("21.59,105.82,21.60,105.83")["flights"] == []


def test_injection_slow_flight_notifies_operator(rid):
    t0 = time.time() - 5
    rid.create_test("slow", {"requested_flights": [_test_flight(t0, n=10, hz=0.25)]})
    msgs = [n for n in rid.user_notifications if n["message"] == "Insufficient update rate"]
    assert msgs


def test_injection_dss_failure_is_412(rid):
    rid.dss.fail_next = DssError(400, "sai")
    with pytest.raises(RidError) as e:
        rid.create_test("bad", {"requested_flights": [_test_flight(time.time())]})
    assert e.value.status == 412 and "bad" not in rid.tests


@pytest.fixture
def rid_api(app, rid, uss_api):
    saved = {k: getattr(app.state, k) for k in ("rid",)}
    app.state.rid = rid
    s = app.state.settings
    app.state.settings = s.model_copy(update={"uss_test_interface": True})
    yield uss_api
    app.state.settings = s
    for k, v in saved.items():
        setattr(app.state, k, v)


def test_rid_api_auth_and_flights(client, rid, rid_api):
    view = "/rid/v2/uss/flights?view=21.59,105.82,21.60,105.83"
    assert client.get(view).status_code == 401
    assert client.get(view, headers=rid_api(scope="utm.strategic_coordination")).status_code == 403
    r = client.get(view, headers=rid_api(scope="rid.display_provider"))
    assert r.status_code == 200 and r.json()["flights"] == []
    assert client.get("/rid/v2/uss/flights?view=21.5,105.8,21.6,105.9", headers=rid_api(scope="rid.display_provider")).status_code == 413
    assert client.get("/rid/v2/uss/flights?view=x", headers=rid_api(scope="rid.display_provider")).status_code == 400
    assert client.get("/rid/v2/uss/flights/x/details", headers=rid_api(scope="rid.display_provider")).status_code == 404
    inj = rid_api(scope="rid.inject_test_data")
    r = client.put("/rid/injection/tests/api1", json={"requested_flights": [_test_flight(time.time() - 5)]}, headers=inj)
    assert r.status_code == 200, r.text
    v = r.json()["version"]
    assert client.get("/rid/injection/user_notifications?after=2026-01-01T00:00:00Z", headers=inj).status_code == 200
    assert client.get("/rid/injection/user_notifications", headers=inj).status_code == 422
    assert client.put("/rid/injection/tests/api2", json={"requested_flights": []}, headers=rid_api(scope="rid.display_provider")
                      ).status_code == 403
    assert client.delete(f"/rid/injection/tests/api1/{v}", headers=inj).status_code == 200


def test_rid_api_off_by_default(client):
    assert client.get("/rid/v2/uss/flights?view=21.59,105.82,21.60,105.83", headers={"Authorization": "Bearer x"}).status_code == 401


@pytest.mark.skipif(not os.environ.get("B1_TEST_DSS_URL"), reason="cần DSS InterUSS cục bộ (B1_TEST_DSS_URL)")
def test_live_isa(app):
    """Tạo, kéo dài rồi xoá ISA của một chuyến ở DSS InterUSS thật (dummy-oauth)."""
    from b1.config import Settings
    from b1.uss.dss import DssClient

    s = Settings(database_url="postgresql://x/x", uss_enabled=True, dss_url=os.environ["B1_TEST_DSS_URL"],
                 dss_audience=os.environ.get("B1_TEST_DSS_AUDIENCE"), uss_auth_kind="dummy",
                 uss_token_url=os.environ.get("B1_TEST_USS_TOKEN_URL", "http://localhost:8085/token"),
                 uss_client_id="uss_b1", uss_base_url="http://b1.test")
    ops = FakeOps()
    uss = UssService(app.state.sessionmaker, s, operations=ops, airspace=FakeAirspace(), audit=FakeAudit(), dss=DssClient(s))
    svc = RidService(app.state.sessionmaker, s, operations=ops, airspace=FakeAirspace(), registry=None, audit=FakeAudit(), uss=uss)
    now = dt.datetime.now(dt.timezone.utc)
    fid = uuid.uuid4()
    ops.flights[fid] = {"id": fid, "state": "cleared", "block_ids": ["A"], "starts_at": now, "ends_at": now + dt.timedelta(minutes=20)}
    assert svc.sync(now)["created"] == 1
    svc.remove_orphans()   # ISA mồ côi của lần chạy trước (nếu có) bị xoá, ISA đang dùng giữ nguyên
    sq = [(p[1], p[0]) for p in FakeAirspace().block_extents()["A"]["geometry"]["coordinates"][0][:4]]
    ours = [x for x in svc.dss.search_isas(sq) if x["uss_base_url"] == "http://b1.test/rid/v2"]
    assert len(ours) == 1
    assert svc.sync(now + dt.timedelta(minutes=40))["extended"] == 1
    ops.flights[fid]["state"] = "landed"
    assert svc.sync(now)["deleted"] == 1
