"""Phần mềm thiết bị Network Remote ID trên Raspberry Pi (netrid_device): ký yêu cầu, kiểm bản tin can thiệp, xác nhận."""
from __future__ import annotations

import uuid

from cryptography.hazmat.primitives.asymmetric import ec

from netrid_device.__main__ import Device, public_jwk
from tests.test_netrid import dso, head, stop_flight  # noqa: F401  (fixture)
from tests.test_stop_ladder import airborne


def device(client, head, uas: str) -> Device:
    key = ec.generate_private_key(ec.SECP256R1())
    dev = Device(f"RID-{uuid.uuid4().hex[:8]}", uas, key, "http://testserver", True)
    dev.c = client  # TestClient là một httpx.Client
    r = client.post("/v1/netrid/devices", headers=head, json={"device_id": dev.device_id, "uas_id": uas, "profile": "guardian",
                                                              "public_jwk": public_jwk(key)})
    assert r.status_code == 201, r.text
    dev.refresh_keys()
    return dev


def test_pi_device_heartbeat_command_ack(client, app, flying, head, dso):  # noqa: F811
    f = flying()
    airborne(client, app, f)
    dev = device(client, head, f["uas"])
    path = f"/netrid/v1/devices/{dev.device_id}"
    r = dev.call("POST", f"{path}/heartbeat", {"ready": True, "fc_link": True, "lat": 11.13, "lon": 106.44, "alt_m": 120.0})
    assert r.status_code == 200, r.text
    cid = stop_flight(client, dso, f, action="RTL")
    items = dev.call("GET", f"{path}/interventions", params={"after": 0, "wait": 1}).json()["items"]
    cmd, why = dev.check(items[0])
    assert why is None and cmd["command"] == "RTL" and cmd["id"] == cid
    assert "seq" in dev.check(items[0])[1]  # gửi lại bản tin cũ bị từ chối
    r = dev.call("POST", f"{path}/interventions/{cid}/ack", {"result": "accepted"})
    assert r.status_code == 200 and r.json()["ackChannel"] == "netrid"
    other = Device(dev.device_id, "UAS-KHAC", dev.key, "http://testserver", True)
    other.b1_keys = dev.b1_keys
    assert other.check(items[0])[1] == "lệnh không dành cho phương tiện này"
