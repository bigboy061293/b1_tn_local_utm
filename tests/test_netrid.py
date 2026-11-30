"""I-10 (chờ duyệt, giao thức tạm): lệnh tới phương tiện qua thiết bị Network Remote ID, song song với kênh của khách (I-07)."""
from __future__ import annotations

import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from b1.identity.roles import Role
from tests.test_stop_ladder import airborne
from twin.netrid import DeviceKey


@pytest.fixture
def head(make_user):
    return make_user(Role.CORRIDOR_HEAD)[1]


@pytest.fixture
def dso(make_user):
    return make_user(Role.DUTY_SAFETY_OFFICER)[1]


def register(client, head, uas: str, profile: str = "guardian") -> DeviceKey:
    dev = DeviceKey(f"NRID-{uuid.uuid4().hex[:10]}", uas)
    dev.load_jwks(client.get("/v1/signing-keys").json())
    r = client.post("/v1/netrid/devices", headers=head,
                    json={"device_id": dev.device_id, "uas_id": uas, "profile": profile, "public_jwk": dev.public_jwk})
    assert r.status_code == 201, r.text
    return dev


def call(client, dev: DeviceKey, method: str, tail: str, payload: dict | None = None, **kw):
    path = f"/netrid/v1/devices/{dev.device_id}{tail}"
    h, body = dev.request(method, path, payload)
    return client.request(method, path, headers=h, content=body or None, **kw)


def stop_flight(client, dso, f, action="LAND") -> str:
    r = client.post("/v1/stops", headers=dso, json={"level": 1, "action": action, "reason": "thử kênh I-10", "flight_id": str(f["fid"])})
    assert r.status_code == 201, r.text
    return r.json()["command_ids"][0]


def test_register_revoke_permissions(client, app, head, dso, make_user):
    dev = DeviceKey(f"NRID-{uuid.uuid4().hex[:10]}", "UAS-TEST-1")
    body = {"device_id": dev.device_id, "uas_id": "UAS-TEST-1", "profile": "identification", "public_jwk": dev.public_jwk}
    assert client.post("/v1/netrid/devices", headers=dso, json=body).status_code == 403
    _, head_nomfa = make_user(Role.CORRIDOR_HEAD, mfa=False)
    assert client.post("/v1/netrid/devices", headers=head_nomfa, json=body).status_code in (401, 403)
    priv = {**dev.public_jwk, "d": "AAAA"}
    assert client.post("/v1/netrid/devices", headers=head, json={**body, "public_jwk": priv}).status_code == 400
    assert client.post("/v1/netrid/devices", headers=head, json={**body, "profile": "other"}).status_code == 422
    r = client.post("/v1/netrid/devices", headers=head, json=body)
    assert r.status_code == 201 and r.json()["state"] == "active" and r.json()["online"] is False
    row_id = r.json()["id"]
    assert client.post("/v1/netrid/devices", headers=head, json=body).status_code == 409
    items = client.get("/v1/netrid/devices?uas_id=UAS-TEST-1", headers=dso).json()["items"]
    assert [x["device_id"] for x in items] == [dev.device_id]
    assert call(client, dev, "POST", "/heartbeat", {"ready": True}).status_code == 200
    assert client.get("/v1/netrid/devices?uas_id=UAS-TEST-1", headers=dso).json()["items"][0]["online"] is True
    assert client.post(f"/v1/netrid/devices/{dev.device_id}/revoke", headers=dso, json={"reason": "thử"}).status_code == 403
    r = client.post(f"/v1/netrid/devices/{dev.device_id}/revoke", headers=head, json={"reason": "mất thiết bị"})
    assert r.status_code == 200 and r.json()["state"] == "revoked"
    assert call(client, dev, "POST", "/heartbeat", {"ready": True}).status_code == 401  # thu hồi rồi thì không gọi được
    # Đăng ký lại sau khi thu hồi (khoá mới)
    dev2 = DeviceKey(dev.device_id, "UAS-TEST-1")
    assert client.post("/v1/netrid/devices", headers=head, json={**body, "public_jwk": dev2.public_jwk}).status_code == 201
    assert call(client, dev, "POST", "/heartbeat", {"ready": True}).status_code == 401  # khoá cũ hết hiệu lực
    assert call(client, dev2, "POST", "/heartbeat", {"ready": True}).status_code == 200
    _, aud = make_user(Role.AUDITOR)
    acts = [x["action"] for x in client.get(f"/v1/audit?target_id={row_id}", headers=aud).json()["items"]]
    assert "netrid.device.approve" in acts and "netrid.device.revoke" in acts


def test_device_request_signature_rejections(client, head):
    dev = register(client, head, f"UAS-{uuid.uuid4().hex[:8]}")
    path = f"/netrid/v1/devices/{dev.device_id}/heartbeat"
    ok = b'{"ready": true}'
    hdr = {"Content-Type": "application/json"}

    def post(auth, body=ok, p=path):
        return client.post(p, headers={**hdr, **({"Authorization": auth} if auth else {})}, content=body)

    assert post(dev.auth("POST", path, ok)).status_code == 200
    assert post(None).status_code == 401
    assert post("Bearer x").status_code == 401
    other = DeviceKey(dev.device_id, dev.uas_id)  # đúng mã thiết bị, sai khoá
    assert post(other.auth("POST", path, ok)).status_code == 401
    assert post(dev.auth("POST", path, ok, iat=time.time() - 120)).status_code == 401  # cũ
    a = dev.auth("POST", path, ok)
    assert post(a).status_code == 200
    r = post(a)  # gửi lại nguyên yêu cầu
    assert r.status_code == 401 and "jti" in r.json()["detail"]
    assert post(dev.auth("POST", path, ok), body=b'{"ready": false}').status_code == 401  # sửa thân
    assert post(dev.auth("POST", path.replace("heartbeat", "x"), ok)).status_code == 401  # ký cho đường dẫn khác
    unknown = DeviceKey("NRID-unknown-0001", "UAS-X")
    p2 = "/netrid/v1/devices/NRID-unknown-0001/heartbeat"
    assert post(unknown.auth("POST", p2, ok), p=p2).status_code == 401


def test_command_reaches_vehicle_via_device_when_customer_silent(client, app, flying, head, dso, make_user):
    f = flying()
    airborne(client, app, f)
    dev = register(client, head, f["uas"])
    stranger = register(client, head, f"UAS-{uuid.uuid4().hex[:8]}")
    cid = stop_flight(client, dso, f)
    # Trạm của khách im lặng; thiết bị hỏi vòng và nhận bản tin can thiệp có ký.
    items = call(client, dev, "GET", "/interventions", params={"wait": 1}).json()["items"]
    assert [x["commandId"] for x in items] == [cid] and items[0]["command"] == "LAND"
    cmd, why = dev.check(items[0])
    assert why is None and cmd["flight_id"] == str(f["fid"]) and cmd["uas_id"] == f["uas"]
    assert call(client, stranger, "GET", "/interventions").json()["items"] == []  # thiết bị của phương tiện khác không thấy
    c = app.state.commands.get(uuid.UUID(cid))
    assert c["state"] == "sent" and [s["channel"] for s in c["sends"]] == ["netrid"]
    # Thiết bị khác không xác nhận hộ được
    assert call(client, stranger, "POST", f"/interventions/{cid}/ack", {"result": "accepted"}).status_code == 404
    r = call(client, dev, "POST", f"/interventions/{cid}/ack", {"result": "accepted"})
    assert r.status_code == 200 and r.json()["state"] == "acknowledged" and r.json()["ackChannel"] == "netrid"
    # Khách xác nhận sau: vẫn ghi kênh tới trước
    client.get(f"/telemetry/v1/flights/{f['fid']}/commands", headers=f["tel"])
    client.post(f"/telemetry/v1/flights/{f['fid']}/commands/{cid}/ack", headers=f["tel"], json={"result": "accepted"})
    c = app.state.commands.get(uuid.UUID(cid))
    assert c["ack_channel"] == "netrid" and {s["channel"] for s in c["sends"]} == {"netrid", "https"}
    _, aud = make_user(Role.AUDITOR)
    log = client.get(f"/v1/audit?action=control.command.ack&target_id={cid}", headers=aud).json()["items"]
    assert len(log) == 1 and "Network Remote ID" in log[0]["actor_label"]
    # Lệnh còn mở thì thiết bị vẫn nhận (bản tin mới, seq tăng); thiết bị khử trùng theo commandId.
    again = call(client, dev, "GET", "/interventions").json()["items"]
    assert again[0]["commandId"] == cid and again[0]["seq"] > items[0]["seq"]
    assert dev.check(again[0])[1] is None
    # Bản tin cũ gửi lại thì thiết bị từ chối (seq không tăng); bản tin của thiết bị khác cũng vậy.
    assert "seq" in dev.check(items[0])[1]
    stranger.last_seq = 0
    other_dev = DeviceKey(stranger.device_id, f["uas"], dev.b1_keys)
    assert "không dành cho thiết bị này" in other_dev.check(again[0])[1]


def test_device_rejects_forged_expired_and_other_vehicle_envelopes(client, app):
    signer = app.state.signer
    dev = DeviceKey("NRID-check-0001", "UAS-OWN")
    dev.load_jwks(client.get("/v1/signing-keys").json())
    now = int(time.time())

    def env(seq=1, aud="NRID-check-0001", uas="UAS-OWN", exp=now + 30, key=None, typ="b1.i10.intervention"):
        claims = {"typ": typ, "iss": "b1", "aud": aud, "seq": seq, "iat": now, "exp": exp,
                  "command": {"id": "c1", "uas_id": uas, "command": "LAND"}}
        tok = signer.sign(claims) if key is None else jwt.encode(claims, key, algorithm="ES256", headers={"kid": signer.kid})
        return {"seq": seq, "commandId": "c1", "command": "LAND", "envelope": tok}

    assert "chữ ký" in dev.check(env(key=ec.generate_private_key(ec.SECP256R1())))[1]
    assert "quá hạn" in dev.check(env(exp=now - 5))[1]
    assert "thiết bị này" in dev.check(env(aud="NRID-other"))[1]
    assert "phương tiện này" in dev.check(env(uas="UAS-OTHER"))[1]
    assert "can thiệp" in dev.check(env(typ="b1.clearance"))[1]
    assert dev.check(env(seq=5))[1] is None
    assert "seq" in dev.check(env(seq=5))[1]
    item = env(seq=6)
    item["command"] = "RTL"
    assert "khác chữ ký" in dev.check(item)[1]


def test_device_rejection_closes_command(client, app, flying, head, dso):
    f = flying()
    airborne(client, app, f)
    dev = register(client, head, f["uas"])
    cid = stop_flight(client, dso, f, "HOLD")
    call(client, dev, "GET", "/interventions")
    r = call(client, dev, "POST", f"/interventions/{cid}/ack", {"result": "rejected", "detail": "mất liên kết bộ điều khiển bay"})
    assert r.status_code == 200 and r.json()["state"] == "rejected"
    c = app.state.commands.get(uuid.UUID(cid))
    assert "thiết bị Network Remote ID" in c["closed_reason"]


def test_long_poll_cursor_waits_after_known_commands(client, app, flying, head, dso):
    f = flying()
    airborne(client, app, f)
    dev = register(client, head, f["uas"])
    cid = stop_flight(client, dso, f)
    first = call(client, dev, "GET", "/interventions").json()["items"]
    assert first[0]["commandId"] == cid and first[0]["commandSeq"] > 0
    t = time.monotonic()
    assert call(client, dev, "GET", "/interventions", params={"after": first[0]["commandSeq"], "wait": 1}).json()["items"] == []
    assert time.monotonic() - t >= 0.9  # chờ thật, không quay rỗng
