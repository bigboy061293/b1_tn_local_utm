"""F-07, AT-08: thang dừng 3 cấp, lệnh tới phương tiện (gửi, xác nhận, thi hành), chặn và mở lại khối."""
from __future__ import annotations

import datetime as dt
import socket
import time
import uuid

import jwt
import pytest

from b1.identity.roles import Role
from tests.conftest import CLEARANCE_BODY, make_sample

CONF = {"reference": "CV-BCT/2026/12", "confirmed_by": "Ban công tác liên ngành"}


def now() -> dt.datetime:
    t = dt.datetime.now(dt.timezone.utc)
    return t.replace(microsecond=t.microsecond // 1000 * 1000)


def tel(client, f, km=2.0, offset=0.0, t=None, **over):
    s = make_sample(f["fid"], f["uas"], t or now(), km=km, offset_m=offset, **over)
    r = client.post(f"/telemetry/v1/flights/{f['fid']}/samples", headers=f["tel"], json={"samples": [s]})
    assert r.status_code == 202 and r.json()["accepted"] == 1, r.text
    return s


def airborne(client, app, f, km=2.0):
    tel(client, f, km=km, t=now() - dt.timedelta(milliseconds=300))
    tel(client, f, km=km)
    assert app.state.operations.flight(f["fid"])["state"] == "airborne"


@pytest.fixture
def dso(make_user):
    return make_user(Role.DUTY_SAFETY_OFFICER)[1]


@pytest.fixture
def lift_all(client, app, make_user):
    yield
    _, h = make_user(Role.DUTY_SAFETY_OFFICER)
    for x in app.state.control.stops(active_only=True):
        if not x["mission_id"]:
            client.post(f"/v1/stops/{x['id']}/lift", headers=h, json=CONF)


def test_device_stop_https_send_ack_execute(client, app, flying, dso, make_user):
    f = flying()
    airborne(client, app, f)
    r = client.post("/v1/stops", headers=dso, json={"level": 1, "action": "LAND", "reason": "thử dừng thiết bị", "flight_id": str(f["fid"])})
    assert r.status_code == 201, r.text
    stop = r.json()
    assert stop["level"] == 1 and stop["state"] == "done" and len(stop["command_ids"]) == 1
    assert [x["flight_id"] for x in stop["flights"]] == [str(f["fid"])]
    # Trạm điều khiển của khách hỏi vòng, kiểm chữ ký của B1, xác nhận.
    items = client.get(f"/telemetry/v1/flights/{f['fid']}/commands?wait=1", headers=f["tel"]).json()["items"]
    assert len(items) == 1 and items[0]["command"] == "LAND" and items[0]["uasId"] == f["uas"]
    jwks = client.get("/v1/signing-keys").json()
    claims = jwt.decode(items[0]["signature"], jwt.PyJWK(jwks["keys"][0]).key, algorithms=["ES256"])
    assert claims["id"] == items[0]["commandId"] and claims["command"] == "LAND" and claims["flight_id"] == str(f["fid"])
    # Người khác không lấy được lệnh của chuyến này
    other = flying()
    assert client.get(f"/telemetry/v1/flights/{f['fid']}/commands", headers=other["tel"]).status_code == 404
    cid = items[0]["commandId"]
    a = client.post(f"/telemetry/v1/flights/{f['fid']}/commands/{cid}/ack", headers=f["tel"], json={"result": "accepted"})
    assert a.status_code == 200 and a.json()["state"] == "acknowledged"
    # Telemetry: chế độ LAND, hạ độ cao → đang thi hành; tắt động cơ → xong.
    tel(client, f, flightMode={"mode": "LAND", "autonomy": "automatic"}, velocity={"groundSpeed": 0.5, "verticalSpeed": -1.5, "track": 0})
    c = app.state.commands.get(uuid.UUID(cid))
    assert c["state"] == "executing" and c["evidence"]["executing"]["mode"] == "LAND"
    tel(client, f, armed=False, altitude={"value": 0.0, "reference": "AGL"}, velocity={"groundSpeed": 0, "verticalSpeed": 0, "track": 0})
    c = app.state.commands.get(uuid.UUID(cid))
    assert c["state"] == "completed" and c["sends"][0]["channel"] == "https"
    assert 0 <= c["latency_s"]["ack"] < 5 and c["latency_s"]["executing"] is not None
    # Đã hỏi vòng xong thì không trả lại lệnh đã đóng
    assert client.get(f"/telemetry/v1/flights/{f['fid']}/commands", headers=f["tel"]).json()["items"] == []
    _, aud = make_user(Role.AUDITOR)
    log = client.get(f"/v1/audit?action=control.stop.issue&target_id={stop['id']}", headers=aud).json()["items"]
    assert len(log) == 1 and log[0]["outcome"] == "ok"
    # Mỗi lệnh có nhật ký riêng: lập, xác nhận (kênh nào), thi hành xong.
    trail = [x["action"] for x in client.get(f"/v1/audit?target_id={cid}", headers=aud).json()["items"]]
    assert sorted(trail) == ["control.command.ack", "control.command.completed", "control.command.issue"]


def test_stop_permissions(client, app, flying, make_user, put_on_duty):
    f = flying()
    body = {"level": 1, "action": "HOLD", "reason": "kiểm quyền", "flight_id": str(f["fid"])}
    for role in (Role.CUSTOMER_OPERATOR, Role.REGULATOR, Role.IT_ENGINEER, Role.FLIGHT_TEST_TECHNICIAN, Role.AUDITOR):
        assert client.post("/v1/stops", headers=make_user(role)[1], json=body).status_code == 403
    assert client.post("/v1/stops", headers=make_user(Role.DUTY_SAFETY_OFFICER, mfa=False)[1], json=body).status_code == 403
    uid, head = make_user(Role.CORRIDOR_HEAD)
    r = client.post("/v1/stops", headers=head, json=body)
    assert r.status_code == 409 and "ca trực" in r.json()["detail"]
    put_on_duty(uid)
    r = client.post("/v1/stops", headers=head, json=body)  # chuyến đã cho phép, chưa bay: rút cho phép
    assert r.status_code == 201 and r.json()["suspended_flight_ids"] == [str(f["fid"])] and r.json()["command_ids"] == []
    assert app.state.operations.flight(f["fid"])["state"] == "suspended"
    assert client.post("/v1/stops", headers=head, json={"level": 2, "action": "LAND", "reason": "x"}).status_code == 422


def test_block_stop_hits_only_its_block_and_reopens_with_confirmation(client, app, flying, live_block2, dso, lift_all):
    a, b, c = flying(), flying(block_ids=("block-2",)), flying(block_ids=("block-2",))
    airborne(client, app, a, km=3.0)
    airborne(client, app, b, km=20.0)
    r = client.post("/v1/stops", headers=dso, json={"level": 2, "block_id": "block-2", "action": "RTL", "reason": "thử dừng khối"})
    assert r.status_code == 201, r.text
    stop = r.json()
    hit = {x["flight_id"] for x in stop["flights"]}
    assert str(b["fid"]) in hit and str(a["fid"]) not in hit
    assert str(c["fid"]) in stop["suspended_flight_ids"] and app.state.operations.flight(c["fid"])["state"] == "suspended"
    assert client.get(f"/telemetry/v1/flights/{a['fid']}/commands", headers=a["tel"]).json()["items"] == []
    assert client.get(f"/telemetry/v1/flights/{b['fid']}/commands", headers=b["tel"]).json()["items"][0]["command"] == "RTL"
    # Không cho phép cất cánh mới trong khối đang dừng; khối khác vẫn được.
    d = flying(block_ids=("block-1",))
    assert app.state.operations.flight(d["fid"])["state"] == "cleared"
    e_id = app.state.operations.create_flight(request_ref="HL-TEST-B2", uas_id="SIM0009", customer_id=None,
                                              starts_at=now() + dt.timedelta(minutes=5), ends_at=now() + dt.timedelta(minutes=50),
                                              block_ids=["block-2"], bvlos=True)
    r = client.post(f"/v1/flights/{e_id}/takeoff-clearance", headers=dso, json=CLEARANCE_BODY)
    assert r.status_code == 409 and any(x["code"] == "NOT_STOPPED" for x in r.json()["detail"]["failed"])
    # Mở lại: thiếu xác nhận của Ban công tác liên ngành thì không được
    assert client.post(f"/v1/stops/{stop['id']}/lift", headers=dso, json={"reference": "", "confirmed_by": "x"}).status_code == 422
    r = client.post(f"/v1/stops/{stop['id']}/lift", headers=dso, json=CONF)
    assert r.status_code == 200 and r.json()["state"] == "lifted" and r.json()["lift_confirmation"]["reference"] == CONF["reference"]
    # Chuyến bị rút cho phép về đã xếp lịch, phải cho phép lại; bản ghi cũ bị thu hồi.
    assert app.state.operations.flight(c["fid"])["state"] == "scheduled"
    assert client.post(f"/v1/flights/{c['fid']}/takeoff-clearance", headers=dso, json=CLEARANCE_BODY).status_code == 200
    assert client.post(f"/v1/flights/{e_id}/takeoff-clearance", headers=dso, json=CLEARANCE_BODY).status_code == 200
    assert client.post(f"/v1/stops/{stop['id']}/lift", headers=dso, json=CONF).status_code == 409


def test_corridor_stop_reaches_every_airborne_flight(client, app, flying, live_block2, dso, lift_all):
    fs = [flying(), flying(block_ids=("block-2",)), flying(block_ids=("block-1", "block-2"))]
    for f, km in zip(fs, (2.0, 20.0, 14.0)):
        airborne(client, app, f, km=km)
    r = client.post("/v1/stops", headers=dso, json={"level": 3, "action": "LAND", "reason": "thử dừng toàn hành lang"})
    stop = r.json()
    assert {str(f["fid"]) for f in fs} <= {x["flight_id"] for x in stop["flights"]}
    assert len(stop["command_ids"]) == len(stop["flights"])
    assert {x["ref"] for x in app.state.control.stops_covering(["block-3"])} == {stop["ref"]}
    cmds = client.get(f"/v1/stops/{stop['id']}", headers=dso).json()["commands"]
    assert {c["flight_id"] for c in cmds} == {x["flight_id"] for x in stop["flights"]} and all(c["kind"] == "LAND" for c in cmds)


def test_unacked_and_unexecuted_commands_raise_alerts(client, app, flying, dso, monkeypatch):
    f = flying()
    airborne(client, app, f)
    stop = client.post("/v1/stops", headers=dso, json={"level": 1, "action": "HOLD", "reason": "không ai trả lời",
                                                         "flight_id": str(f["fid"])}).json()
    monkeypatch.setattr(app.state.settings, "command_ack_timeout_s", 0.0)
    monkeypatch.setattr(app.state.settings, "command_exec_timeout_s", 0.0)
    app.state.commands.tick()
    kinds = {a["kind"] for a in app.state.monitor.alerts(flight_id=f["fid"], open_only=True)}
    assert {"COMMAND_UNACKED", "COMMAND_NOT_EXECUTED"} <= kinds
    inc = [x for x in app.state.incidents.list() if stop["ref"] in x["title"]]
    assert inc and {fl["kind"] for fl in app.state.incidents.get(uuid.UUID(inc[0]["id"]))["links"]["failures"]} >= {"COMMAND_UNACKED"}
    # Phương tiện dừng lại (tốc độ ≈ 0): HOLD xong, cảnh báo chưa thi hành tự giải toả
    tel(client, f, velocity={"groundSpeed": 0.2, "verticalSpeed": 0.0, "track": 0}, flightMode={"mode": "LOITER", "autonomy": "assisted"})
    assert app.state.commands.get(uuid.UUID(stop["command_ids"][0]))["state"] == "completed"
    assert not app.state.monitor.is_open(f["fid"], "COMMAND_NOT_EXECUTED")
    # Khách từ chối lệnh mới → cảnh báo
    stop2 = client.post("/v1/stops", headers=dso, json={"level": 1, "action": "LAND", "reason": "từ chối",
                                                          "flight_id": str(f["fid"])}).json()
    cid = stop2["command_ids"][0]
    r = client.post(f"/telemetry/v1/flights/{f['fid']}/commands/{cid}/ack", headers=f["tel"], json={"result": "rejected", "detail": "đang cất cánh"})
    assert r.json()["state"] == "rejected" and app.state.monitor.is_open(f["fid"], "COMMAND_REJECTED")


def test_newer_command_supersedes_older(client, app, flying, dso):
    f = flying()
    airborne(client, app, f)
    s1 = client.post("/v1/stops", headers=dso, json={"level": 1, "action": "HOLD", "reason": "dừng", "flight_id": str(f["fid"])}).json()
    s2 = client.post("/v1/stops", headers=dso, json={"level": 1, "action": "LAND", "reason": "hạ cánh", "flight_id": str(f["fid"])}).json()
    assert "command_ids" in s2, s2
    assert app.state.commands.get(uuid.UUID(s1["command_ids"][0]))["state"] == "superseded"
    items = client.get(f"/telemetry/v1/flights/{f['fid']}/commands", headers=f["tel"]).json()["items"]
    assert [x["commandId"] for x in items] == s2["command_ids"]



def test_stale_sample_of_older_command_keeps_newer_open(client, app, flying, dso):
    """AT-08 cấp 3 đè lệnh RTL cấp 1: một mẫu telemetry đang xử lý lệnh cũ không được bỏ lệnh mới khỏi bộ đệm thi hành."""
    f = flying()
    airborne(client, app, f)
    cmds = app.state.commands
    s1 = client.post("/v1/stops", headers=dso, json={"level": 1, "action": "RTL", "reason": "quay về", "flight_id": str(f["fid"])}).json()
    s2 = client.post("/v1/stops", headers=dso, json={"level": 1, "action": "LAND", "reason": "hạ cánh", "flight_id": str(f["fid"])}).json()
    assert "command_ids" in s1, s1
    cmds._drop(f["fid"], uuid.UUID(s1["command_ids"][0]))  # như observe() với lệnh RTL đã bị thay
    assert cmds._load()[f["fid"]]["id"] == uuid.UUID(s2["command_ids"][0])
    tel(client, f, flightMode={"mode": "LAND", "autonomy": "automatic"}, velocity={"groundSpeed": 0.5, "verticalSpeed": -1.5, "track": 0})
    assert cmds.get(uuid.UUID(s2["command_ids"][0]))["state"] == "executing"

def test_mavlink_command_long_and_ack(client, app, flying, dso):
    from b1.telemetry import mavlink as M
    f = flying()
    airborne(client, app, f)
    key = bytes(range(32))
    client.post(f"/telemetry/v1/flights/{f['fid']}/mavlink", headers=f["tel"], json={"sysid": 91, "signing_key_hex": key.hex()})
    gw = M.MavlinkGateway(app.state.telemetry, app.state.sessionmaker, "127.0.0.1", 0)
    gw.start()
    try:
        gw.on_command_ack = app.state.commands.ack_mavlink
        app.state.commands.attach("mavlink", gw)
        port = gw._sock.getsockname()[1]
        veh = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        veh.bind(("127.0.0.1", 0))
        veh.settimeout(3)
        ts = int((time.time() - 1420070400) * 100_000)
        veh.sendto(M.encode(0, (3, 2, 3, 128 | 4, 4, 3), sysid=91, compid=1, key=key, sign_timestamp=ts), ("127.0.0.1", port))
        for _ in range(50):
            if 91 in gw.addrs:
                break
            time.sleep(0.02)
        stop = client.post("/v1/stops", headers=dso, json={"level": 1, "action": "RTL", "reason": "MAVLink", "flight_id": str(f["fid"])}).json()
        data, _ = veh.recvfrom(1024)
        frames, bad = M.decode(data, {250: key})
        assert bad == 0 and frames[0].name == "COMMAND_LONG" and frames[0].signed and frames[0].signature_ok
        fl = frames[0].fields()
        assert fl["command"] == 20 and fl["target_system"] == 91
        veh.sendto(M.encode(77, (20, 0, 0, 0, 250, 190), sysid=91, compid=1, key=key, sign_timestamp=ts + 10), ("127.0.0.1", port))
        for _ in range(100):
            c = app.state.commands.get(uuid.UUID(stop["command_ids"][0]))
            if c["acked_at"]:
                break
            time.sleep(0.02)
        assert c["state"] == "acknowledged" and c["ack_channel"] == "mavlink" and c["sends"][0]["channel"] == "mavlink"
        veh.close()
    finally:
        app.state.commands.pushers.pop("mavlink", None)
        gw.stop()


def test_mqtt_ack_path(app, flying, client, dso):
    import json

    from b1.telemetry.mqtt import MqttBridge
    f = flying()
    airborne(client, app, f)
    stop = client.post("/v1/stops", headers=dso, json={"level": 1, "action": "LAND", "reason": "MQTT", "flight_id": str(f["fid"])}).json()
    br = MqttBridge(app.state.telemetry, "mqtt://localhost:1")
    assert br.send({"commandId": "x"}, "LAND", f["fid"]) is None  # chưa kết nối máy chủ MQTT
    br.on_command_ack = lambda cid, fid, result, detail: app.state.commands.ack(cid, "mqtt", result, detail, flight_id=fid)
    cid = stop["command_ids"][0]
    br.handle(f"b1/v1/commands/{f['fid']}/ack", json.dumps({"commandId": cid, "result": "accepted"}).encode())
    assert app.state.commands.get(uuid.UUID(cid))["ack_channel"] == "mqtt"
