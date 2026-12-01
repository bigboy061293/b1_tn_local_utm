"""Thiết bị Network Remote ID giả lập cho bản sao số và kiểm thử (I-10, giao thức tạm của B1, xem b1/netrid/service.py).

`DeviceKey` là phần giao thức thuần: ký yêu cầu gửi B1 và kiểm bản tin can thiệp B1 gửi xuống. `NetridLink` gắn vào một
`twin.vehicle.Vehicle`: gửi nhịp tim 1 Hz, hỏi vòng dài bản tin can thiệp, kiểm rồi chuyển lệnh cho phương tiện, xác nhận có ký.
Thiết bị cấu hình giám hộ (guardian) can thiệp được bộ điều khiển bay; ở bản sao số, nó gọi thẳng `Vehicle.command`.
"""
from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
import uuid

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import ec


def _b64(n: int) -> str:
    return base64.urlsafe_b64encode(n.to_bytes(32, "big")).rstrip(b"=").decode()


def body_sha(body: bytes) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(body).digest()).rstrip(b"=").decode()


class DeviceKey:
    def __init__(self, device_id: str, uas_id: str, b1_keys: dict | None = None):
        self.device_id, self.uas_id = device_id, uas_id
        self.key = ec.generate_private_key(ec.SECP256R1())
        n = self.key.public_key().public_numbers()
        self.public_jwk = {"kty": "EC", "crv": "P-256", "x": _b64(n.x), "y": _b64(n.y)}
        self.b1_keys = b1_keys or {}  # kid → khoá công khai của B1 (từ /v1/signing-keys)
        self.last_seq = 0

    def load_jwks(self, jwks: dict) -> None:
        self.b1_keys = {k["kid"]: jwt.PyJWK(k).key for k in jwks["keys"]}

    def auth(self, method: str, path: str, body: bytes = b"", *, iat: float | None = None, jti: str | None = None) -> str:
        claims = {"sub": self.device_id, "iat": int(iat if iat is not None else time.time()), "jti": jti or uuid.uuid4().hex,
                  "htm": method, "htu": path, "bsha": body_sha(body)}
        return "Device " + jwt.encode(claims, self.key, algorithm="ES256")

    def request(self, method: str, path: str, payload: dict | None = None) -> tuple[dict, bytes]:
        """Header và thân (bytes) đã ký cho một yêu cầu."""
        body = json.dumps(payload).encode() if payload is not None else b""
        h = {"Authorization": self.auth(method, path, body)}
        if payload is not None:
            h["Content-Type"] = "application/json"
        return h, body

    def check(self, item: dict) -> tuple[dict | None, str | None]:
        """Kiểm một bản tin can thiệp. Trả (lệnh, None) nếu hợp lệ, (None, lý do) nếu phải từ chối (AT-14)."""
        try:
            kid = jwt.get_unverified_header(item["envelope"]).get("kid")
            claims = jwt.decode(item["envelope"], self.b1_keys[kid], algorithms=["ES256"], audience=self.device_id,
                                options={"require": ["aud", "exp", "iat"]})
        except KeyError:
            return None, "khoá ký không phải của B1"
        except jwt.ExpiredSignatureError:
            return None, "bản tin quá hạn"
        except jwt.InvalidAudienceError:
            return None, "bản tin không dành cho thiết bị này"
        except jwt.PyJWTError as e:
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


class NetridLink:
    """Kênh lệnh qua thiết bị Network Remote ID của một phương tiện. Không gửi telemetry I-07 (đó là việc của trạm của khách)."""
    channel = "netrid"

    def __init__(self, vehicle, base: str, device: DeviceKey):
        self.v, self.base, self.dev = vehicle, base, device
        self.seen: set[str] = set()
        self.stats = {"heartbeats": 0, "commands": 0, "acks": 0, "rejected": 0, "errors": 0}
        self.rejections: list[dict] = []
        self.inbox: list[dict] = []  # bản tin đã nhận nguyên dạng, để thử gửi lại, đổi thiết bị (AT-14)
        self.stop = threading.Event()
        self.c = httpx.Client(base_url=base, timeout=30)
        self.hb = httpx.Client(base_url=base, timeout=10)
        self._last_hb = 0.0
        self.after = 0
        self.thread = threading.Thread(target=self._poll, daemon=True)
        self.thread.start()

    def _call(self, client: httpx.Client, method: str, path: str, payload: dict | None = None, params: dict | None = None):
        h, body = self.dev.request(method, path, payload)
        return client.request(method, path, headers=h, content=body or None, params=params)

    def telemetry(self, t_wall: float) -> None:
        """Gọi theo nhịp của Fleet; gửi nhịp tim 1 Hz."""
        if t_wall - self._last_hb < 1.0:
            return
        self._last_hb = t_wall
        s = self.v.snapshot()
        try:
            r = self._call(self.hb, "POST", f"/netrid/v1/devices/{self.dev.device_id}/heartbeat",
                           {"ready": True, "fc_link": True, "lat": s["lat"], "lon": s["lon"], "alt_m": s["alt"]})
            self.stats["heartbeats" if r.status_code == 200 else "errors"] += 1
        except httpx.HTTPError:
            self.stats["errors"] += 1

    def handle(self, item: dict) -> tuple[str, str | None] | None:
        """Kiểm và thi hành một bản tin. None nếu là lệnh đã nhận (khử trùng), không cần xác nhận lại."""
        cmd, why = self.dev.check(item)
        if why is not None:
            self.stats["rejected"] += 1
            self.rejections.append({"t": time.time(), "commandId": item.get("commandId"), "why": why})
            self.v.events.append({"event": "rejected", "t": time.time(), "command_id": item.get("commandId"), "why": why,
                                  "channel": self.channel})
            return None
        if cmd["id"] in self.seen:
            return None
        self.seen.add(cmd["id"])
        self.stats["commands"] += 1
        self.v.command(cmd["command"], cmd["id"], self.channel)
        return "accepted", None

    def _poll(self):
        path = f"/netrid/v1/devices/{self.dev.device_id}/interventions"
        while not self.stop.is_set():
            try:
                r = self._call(self.c, "GET", path, params={"after": self.after, "wait": 20})
                if r.status_code != 200:
                    self.stats["errors"] += 1
                    time.sleep(1)
                    continue
                for item in r.json()["items"]:
                    self.inbox.append({**item, "received_t": time.time()})
                    self.after = max(self.after, int(item.get("commandSeq") or 0))
                    res = self.handle(item)
                    if res is None:
                        continue
                    a = self._call(self.c, "POST", f"{path}/{item['commandId']}/ack", {"result": res[0]})
                    self.stats["acks"] += a.status_code == 200
            except httpx.HTTPError:
                self.stats["errors"] += 1
                time.sleep(0.5)

    def close(self):
        self.stop.set()
