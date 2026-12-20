"""Thiết bị Network Remote ID (I-10, giao thức tạm của B1, xem b1/netrid/service.py) trên Raspberry Pi gắn phương tiện bay.

Pi nối bộ điều khiển bay (PX4, ArduPilot) qua cổng serial TELEM hoặc UDP, và lên B1 qua 4G/5G bằng SIM RIÊNG, khác SIM của
liên kết điều khiển: mất một đường thì lệnh dừng vẫn tới bằng đường kia.

    python -m netrid_device keygen --device-id RID-0001 --key /etc/b1-rid/device.pem
        # in khoá công khai (JWK): cán bộ đăng ký thiết bị trong B1 (POST /v1/netrid/devices, profile guardian)
    python -m netrid_device run --config /etc/b1-rid/device.toml

Việc của thiết bị:
- Nhịp tim 1 Hz lên B1: sẵn sàng, còn liên kết với bộ điều khiển bay, vị trí (GLOBAL_POSITION_INT).
- Hỏi vòng dài bản tin can thiệp. Mỗi bản tin là JWS ES256 của B1: kiểm chữ ký (khoá ở /v1/signing-keys), aud = mã thiết
  bị, hạn, seq tăng, UAS ID, rồi mới chuyển cho bộ điều khiển bay: LAND → MAV_CMD_NAV_LAND, RTL → MAV_CMD_NAV_RETURN_TO_LAUNCH,
  HOLD → chế độ LOITER. Xác nhận lên B1 (accepted khi bộ điều khiển bay báo MAV_RESULT_ACCEPTED, rejected kèm lý do).
- Mọi yêu cầu lên B1 ký bằng khoá riêng của thiết bị (Authorization: Device <JWS>), không có mật khẩu dùng chung.

Cần: python3, httpx, pyjwt[crypto], pymavlink (LGPL-3.0, chỉ chạy trên thiết bị, không đóng vào B1).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import logging
import pathlib
import threading
import time
import tomllib
import uuid

import httpx
import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

log = logging.getLogger("netrid_device")


def _b64(n: int) -> str:
    return base64.urlsafe_b64encode(n.to_bytes(32, "big")).rstrip(b"=").decode()


def body_sha(body: bytes) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(body).digest()).rstrip(b"=").decode()


def load_key(path: str) -> ec.EllipticCurvePrivateKey:
    return serialization.load_pem_private_key(pathlib.Path(path).read_bytes(), password=None)


def public_jwk(key: ec.EllipticCurvePrivateKey) -> dict:
    n = key.public_key().public_numbers()
    return {"kty": "EC", "crv": "P-256", "x": _b64(n.x), "y": _b64(n.y)}


class Device:
    """Ký yêu cầu lên B1 và kiểm bản tin can thiệp B1 gửi xuống (cùng giao thức với twin/netrid.py)."""

    def __init__(self, device_id: str, uas_id: str, key: ec.EllipticCurvePrivateKey, base: str, verify):
        self.device_id, self.uas_id, self.key = device_id, uas_id, key
        self.c = httpx.Client(base_url=base.rstrip("/"), timeout=30, verify=verify)
        self.b1_keys: dict = {}
        self.last_seq = 0
        self.seen: set[str] = set()

    def call(self, method: str, path: str, payload: dict | None = None, params: dict | None = None) -> httpx.Response:
        body = json.dumps(payload).encode() if payload is not None else b""
        claims = {"sub": self.device_id, "iat": int(time.time()), "jti": uuid.uuid4().hex, "htm": method, "htu": path,
                  "bsha": body_sha(body)}
        h = {"Authorization": "Device " + jwt.encode(claims, self.key, algorithm="ES256")}
        if payload is not None:
            h["Content-Type"] = "application/json"
        return self.c.request(method, path, headers=h, content=body or None, params=params)

    def refresh_keys(self) -> None:
        r = self.c.get("/v1/signing-keys")
        r.raise_for_status()
        self.b1_keys = {k["kid"]: jwt.PyJWK(k).key for k in r.json()["keys"]}

    def check(self, item: dict) -> tuple[dict | None, str | None]:
        try:
            kid = jwt.get_unverified_header(item["envelope"]).get("kid")
            if kid not in self.b1_keys:
                self.refresh_keys()
            claims = jwt.decode(item["envelope"], self.b1_keys[kid], algorithms=["ES256"], audience=self.device_id,
                                options={"require": ["aud", "exp", "iat"]})
        except KeyError:
            return None, "khoá ký không phải của B1"
        except jwt.ExpiredSignatureError:
            return None, "bản tin quá hạn"
        except jwt.InvalidAudienceError:
            return None, "bản tin không dành cho thiết bị này"
        except (jwt.PyJWTError, httpx.HTTPError) as e:
            return None, f"chữ ký không hợp lệ: {e}"
        if claims.get("typ") != "b1.i10.intervention":
            return None, "không phải bản tin can thiệp"
        if int(claims.get("seq", 0)) <= self.last_seq:
            return None, "seq không tăng (bản tin cũ gửi lại)"
        c = claims.get("command") or {}
        if c.get("uas_id") != self.uas_id:
            return None, "lệnh không dành cho phương tiện này"
        if c.get("id") != item.get("commandId") or c.get("command") != item.get("command"):
            return None, "nội dung khác chữ ký"
        self.last_seq = int(claims["seq"])
        return c, None


class FlightController:
    """Liên kết MAVLink với bộ điều khiển bay: đọc vị trí, gửi lệnh can thiệp."""

    def __init__(self, url: str, baud: int = 57600):
        from pymavlink import mavutil  # chỉ cần trên thiết bị
        self.mavutil = mavutil
        self.m = mavutil.mavlink_connection(url, baud=baud, source_system=245, source_component=191)
        self.pos: dict | None = None
        self.last_msg = 0.0
        self.acks: dict[int, int] = {}
        self.lock = threading.Lock()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        while True:
            msg = self.m.recv_match(blocking=True, timeout=1)
            if msg is None:
                continue
            self.last_msg = time.time()
            t = msg.get_type()
            if t == "GLOBAL_POSITION_INT":
                self.pos = {"lat": msg.lat / 1e7, "lon": msg.lon / 1e7, "alt_m": msg.alt / 1000.0}
            elif t == "COMMAND_ACK":
                with self.lock:
                    self.acks[msg.command] = msg.result

    @property
    def linked(self) -> bool:
        return time.time() - self.last_msg < 3

    def _command(self, cmd: int, timeout: float = 3.0) -> tuple[bool, str]:
        with self.lock:
            self.acks.pop(cmd, None)
        m = self.m
        m.mav.command_long_send(m.target_system or 1, m.target_component or 1, cmd, 0, 0, 0, 0, 0, 0, 0, 0)
        end = time.time() + timeout
        while time.time() < end:
            with self.lock:
                if cmd in self.acks:
                    r = self.acks.pop(cmd)
                    ok = r == self.mavutil.mavlink.MAV_RESULT_ACCEPTED
                    return ok, "" if ok else f"bộ điều khiển bay trả MAV_RESULT {r}"
            time.sleep(0.05)
        return False, "bộ điều khiển bay không xác nhận trong 3 giây"

    def execute(self, kind: str) -> tuple[bool, str]:
        ml = self.mavutil.mavlink
        if kind == "LAND":
            return self._command(ml.MAV_CMD_NAV_LAND)
        if kind == "RTL":
            return self._command(ml.MAV_CMD_NAV_RETURN_TO_LAUNCH)
        if kind == "HOLD":
            mapping = self.m.mode_mapping() or {}
            if "LOITER" not in mapping:
                return False, "bộ điều khiển bay không có chế độ LOITER"
            self.m.set_mode(mapping["LOITER"])
            with self.lock:
                self.acks.pop(ml.MAV_CMD_DO_SET_MODE, None)
            end = time.time() + 3
            while time.time() < end:
                with self.lock:
                    if ml.MAV_CMD_DO_SET_MODE in self.acks:
                        ok = self.acks.pop(ml.MAV_CMD_DO_SET_MODE) == ml.MAV_RESULT_ACCEPTED
                        return ok, "" if ok else "bộ điều khiển bay từ chối LOITER"
                time.sleep(0.05)
            return False, "bộ điều khiển bay không xác nhận chế độ LOITER"
        return False, f"lệnh lạ {kind}"


def run(cfg: dict) -> None:
    d, b = cfg["device"], cfg["b1"]
    dev = Device(d["id"], d["uas_id"], load_key(d["key"]), b["url"], b.get("ca", True))
    fc = FlightController(cfg["flight_controller"]["url"], int(cfg["flight_controller"].get("baud", 57600)))
    path = f"/netrid/v1/devices/{dev.device_id}"
    while True:
        try:
            dev.refresh_keys()
            break
        except httpx.HTTPError as e:
            log.warning("chưa lấy được khoá ký của B1: %s", e)
            time.sleep(3)

    def heartbeat() -> None:
        while True:
            t = time.time()
            try:
                body = {"ready": fc.linked, "fc_link": fc.linked, "firmware": "netrid_device 0.1", **(fc.pos or {})}
                r = dev.call("POST", f"{path}/heartbeat", body)
                if r.status_code != 200:
                    log.warning("nhịp tim: %s %s", r.status_code, r.text[:200])
            except httpx.HTTPError as e:
                log.warning("nhịp tim: %s", e)
            time.sleep(max(0.0, 1.0 - (time.time() - t)))

    threading.Thread(target=heartbeat, daemon=True).start()
    after = 0
    while True:
        try:
            r = dev.call("GET", f"{path}/interventions", params={"after": after, "wait": 20})
            if r.status_code != 200:
                log.warning("hỏi vòng: %s %s", r.status_code, r.text[:200])
                time.sleep(1)
                continue
            for item in r.json()["items"]:
                after = max(after, int(item.get("commandSeq") or 0))
                cmd, why = dev.check(item)
                if why is not None:
                    log.error("từ chối bản tin %s: %s", item.get("commandId"), why)
                    continue  # bản tin không hợp lệ: không thi hành, không xác nhận
                if cmd["id"] in dev.seen:
                    continue
                dev.seen.add(cmd["id"])
                ok, detail = fc.execute(cmd["command"])
                log.warning("lệnh %s %s: %s %s", cmd["command"], cmd["id"], "đã thi hành" if ok else "KHÔNG thi hành", detail)
                dev.call("POST", f"{path}/interventions/{cmd['id']}/ack",
                         {"result": "accepted" if ok else "rejected", **({"detail": detail[:300]} if detail else {})})
        except httpx.HTTPError as e:
            log.warning("mất liên lạc B1: %s", e)
            time.sleep(1)


def main() -> int:
    ap = argparse.ArgumentParser(prog="netrid_device")
    sub = ap.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen")
    k.add_argument("--device-id", required=True)
    k.add_argument("--key", required=True)
    r = sub.add_parser("run")
    r.add_argument("--config", required=True)
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if a.cmd == "keygen":
        p = pathlib.Path(a.key)
        if p.exists():
            key = load_key(a.key)
        else:
            key = ec.generate_private_key(ec.SECP256R1())
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                            serialization.NoEncryption()))
            p.chmod(0o600)
        print(json.dumps({"device_id": a.device_id, "public_jwk": public_jwk(key)}, indent=1))
        return 0
    cfg = tomllib.loads(pathlib.Path(a.config).read_text())
    run(cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
