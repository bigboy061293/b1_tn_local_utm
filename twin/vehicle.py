"""Phương tiện mô phỏng có trạng thái cho bản sao số (bước 5): bay theo tuyến, nhận lệnh của B1 và thi hành.

Khác `twin.sim` (quỹ đạo định sẵn, không phản hồi), phương tiện ở đây có động học đơn giản và một trạm điều khiển giả:

- AUTO: bay theo các điểm tuyến với tốc độ hành trình; LOITER (lệnh HOLD): hãm về 0 và giữ chỗ;
  LAND: hãm ngang về 0, đồng thời hạ 1,5 m/s tới đất rồi tắt động cơ; RTL: quay về điểm cất cánh rồi hạ cánh.
- Gia tốc ngang tối đa `brake` (mặc định 4 m/s², thấp hơn khả năng hãm thường gặp của đa cánh quạt để thận trọng).
- Trạm điều khiển chuyển lệnh cho lái tự động sau `react_s` (mặc định 0,3 s).

Đây là giả định của bản sao số, không phải số đo trên phương tiện thật; kết quả vượt ranh phụ thuộc vào chúng.
Phần B1 chịu trách nhiệm là từ mẫu telemetry vượt ranh đến lúc trạm điều khiển nhận và xác nhận lệnh.

Ba kênh liên kết giống trạm điều khiển của khách thật:
- `HttpsLink`: gửi mẫu I-07 qua HTTPS, hỏi vòng dài lệnh, kiểm chữ ký JWS của B1, xác nhận;
- `MqttLink`: đăng mẫu lên `b1/v1/telemetry/{flightId}`, nhận lệnh trên `b1/v1/commands/{flightId}`, xác nhận trên `…/ack`;
- `MavlinkLink`: gửi HEARTBEAT, SYSTEM_TIME, SYS_STATUS, GPS_RAW_INT, GLOBAL_POSITION_INT có ký; nhận COMMAND_LONG có ký của B1,
  trả COMMAND_ACK.

Thêm kênh phụ `twin.netrid.NetridLink` (thiết bị Network Remote ID, I-10) bằng `Fleet.attach`.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import queue
import socket
import threading
import time
import uuid

import httpx
import jwt

from b1.telemetry import mavlink as mv
from twin.sim import TO_WGS, iso_ms

MODE_MAV = {"AUTO": 3, "LOITER": 5, "RTL": 6, "LAND": 9}
MAV_KIND = {21: "LAND", 20: "RTL", 193: "HOLD"}
KIND_MODE = {"LAND": "LAND", "RTL": "RTL", "HOLD": "LOITER"}
TERRAIN_M = 25.0


class Vehicle:
    """Động học điểm khối lượng trong hệ UTM 48N (m). Gọi step() đều đặn; command() an toàn đa luồng."""

    def __init__(self, flight_id: str, uas_id: str, route: list[tuple[float, float]], speed: float = 15.0, alt: float = 100.0,
                 brake: float = 4.0, descent: float = 1.5, react_s: float = 0.3, name: str = ""):
        self.flight_id, self.uas_id, self.name = flight_id, uas_id, name or uas_id
        self.route, self.wp = list(route), 1
        self.x, self.y = route[0]
        self.home = route[0]
        self.alt, self.speed, self.brake, self.descent, self.react_s = alt, speed, brake, descent, react_s
        dx, dy = route[1][0] - route[0][0], route[1][1] - route[0][1]
        n = math.hypot(dx, dy) or 1.0
        self.vx, self.vy, self.vz = speed * dx / n, speed * dy / n, 0.0
        self.heading = math.degrees(math.atan2(dx, dy)) % 360
        self.mode, self.armed = "AUTO", True
        self.battery = 80.0
        self.lock = threading.Lock()
        self.pending: list[tuple[float, str, str]] = []  # (giờ áp dụng, loại lệnh, mã lệnh)
        self.events: list[dict] = []  # nhật ký phía phương tiện
        self.track: list[tuple[float, float, float, float, str]] = []  # (t, x, y, alt, mode)
        self.mode_mono = {"AUTO": time.monotonic()}

    def command(self, kind: str, command_id: str, channel: str) -> None:
        """Một lệnh có thể tới qua hai kênh (trạm của khách và thiết bị Network Remote ID): chỉ thi hành lần tới đầu."""
        now = time.time()
        with self.lock:
            if any(e["event"] == "received" and e["command_id"] == command_id for e in self.events):
                self.events.append({"event": "duplicate", "t": now, "command": kind, "command_id": command_id, "channel": channel})
                return
            self.pending.append((time.monotonic() + self.react_s, kind, command_id))
            self.events.append({"event": "received", "t": now, "command": kind, "command_id": command_id, "channel": channel})

    def step(self, dt_s: float, t_wall: float) -> None:
        with self.lock:
            due = [p for p in self.pending if p[0] <= time.monotonic()]
            self.pending = [p for p in self.pending if p[0] > time.monotonic()]
        for _, kind, cid in due:
            if self.armed:
                self.mode = KIND_MODE[kind]
                self.mode_mono.setdefault(self.mode, time.monotonic())
                self.events.append({"event": "mode", "t": t_wall, "mode": self.mode, "command_id": cid})
        if not self.armed:
            self.vx = self.vy = self.vz = 0.0
            return
        tvx = tvy = 0.0
        if self.mode == "AUTO" and self.wp < len(self.route):
            tx, ty = self.route[self.wp]
            dx, dy = tx - self.x, ty - self.y
            d = math.hypot(dx, dy)
            if d < 5.0:
                self.wp += 1
            else:
                tvx, tvy = self.speed * dx / d, self.speed * dy / d
        elif self.mode == "RTL":
            dx, dy = self.home[0] - self.x, self.home[1] - self.y
            d = math.hypot(dx, dy)
            if d < 3.0 and math.hypot(self.vx, self.vy) < 1.0:
                self.mode = "LAND"
                self.events.append({"event": "mode", "t": t_wall, "mode": "LAND", "command_id": None})
            else:
                v = min(self.speed, math.sqrt(2 * self.brake * max(d - 1.0, 0.0)))  # hãm kịp tại điểm về
                tvx, tvy = v * dx / max(d, 1e-6), v * dy / max(d, 1e-6)
        # Giới hạn gia tốc ngang.
        ax, ay = (tvx - self.vx) / dt_s, (tvy - self.vy) / dt_s
        a = math.hypot(ax, ay)
        if a > self.brake:
            ax, ay = ax * self.brake / a, ay * self.brake / a
        self.vx += ax * dt_s
        self.vy += ay * dt_s
        self.vz = -self.descent if self.mode == "LAND" else 0.0
        self.x += self.vx * dt_s
        self.y += self.vy * dt_s
        self.alt = max(0.0, self.alt + self.vz * dt_s)
        if math.hypot(self.vx, self.vy) > 0.3:
            self.heading = math.degrees(math.atan2(self.vx, self.vy)) % 360
        self.battery = max(0.0, self.battery - 0.01 * dt_s)
        if self.alt <= 0.0 and self.mode == "LAND":
            self.armed, self.vx, self.vy, self.vz = False, 0.0, 0.0, 0.0
            self.events.append({"event": "landed", "t": t_wall})
        self.track.append((t_wall, self.x, self.y, self.alt, self.mode))

    def snapshot(self) -> dict:
        lon, lat = TO_WGS(self.x, self.y)
        return {"lat": lat, "lon": lon, "alt": self.alt, "vx": self.vx, "vy": self.vy, "vz": self.vz, "heading": self.heading,
                "gs": math.hypot(self.vx, self.vy), "mode": self.mode, "armed": self.armed, "battery": self.battery}

    def sample(self, t_wall: float) -> dict:
        s = self.snapshot()
        return {
            "flightId": self.flight_id, "uasId": self.uas_id,
            "timeSource": iso_ms(dt.datetime.fromtimestamp(t_wall, dt.timezone.utc)),
            "position": {"lat": round(s["lat"], 7), "lon": round(s["lon"], 7)},
            "altitude": {"value": round(s["alt"], 2), "reference": "AGL"},
            "velocity": {"groundSpeed": round(s["gs"], 2), "verticalSpeed": round(s["vz"], 2), "track": round(s["heading"], 1)},
            "gnss": {"fixType": "3d", "satellites": 16, "hdop": 0.8},
            "energy": {"batteryPercent": round(s["battery"], 1), "voltage": 46.5},
            "flightMode": {"mode": s["mode"], "autonomy": "automatic"},
            "armed": s["armed"], "safetyFlags": [], "c2Link": {"state": "ok"},
        }


class Jwks:
    """Khoá công khai của B1 để trạm điều khiển kiểm chữ ký lệnh (ES256)."""

    def __init__(self, base: str):
        self.keys = {k["kid"]: jwt.PyJWK(k).key for k in httpx.get(f"{base}/v1/signing-keys", timeout=10).json()["keys"]}

    def verify(self, msg: dict, flight_id: str, uas_id: str) -> str | None:
        """Trả lý do từ chối, hoặc None nếu lệnh hợp lệ cho phương tiện này."""
        try:
            kid = jwt.get_unverified_header(msg["signature"]).get("kid")
            claims = jwt.decode(msg["signature"], self.keys[kid] if kid in self.keys else next(iter(self.keys.values())),
                                algorithms=["ES256"])
        except Exception as e:  # noqa: BLE001
            return f"chữ ký không hợp lệ: {e}"
        if claims.get("id") != msg["commandId"] or claims.get("command") != msg["command"]:
            return "nội dung lệnh khác chữ ký"
        if claims.get("flight_id") != flight_id or (uas_id and claims.get("uas_id") not in ("", uas_id)):
            return "lệnh không dành cho phương tiện này"
        exp = dt.datetime.fromisoformat(claims["expires_at"].replace("Z", "+00:00"))
        if exp < dt.datetime.now(dt.timezone.utc):
            return "lệnh đã hết hạn"
        return None


class _Base:
    channel = ""

    def __init__(self, vehicle: Vehicle):
        self.v = vehicle
        self.seen: set[str] = set()
        self.stats = {"sent": 0, "commands": 0, "acks": 0, "rejected": 0, "errors": 0}
        self.stop = threading.Event()

    def _on_command(self, msg: dict, jwks: Jwks) -> tuple[str, str | None]:
        why = jwks.verify(msg, self.v.flight_id, self.v.uas_id)
        if msg["commandId"] not in self.seen:
            self.seen.add(msg["commandId"])
            self.stats["commands"] += 1
            if why is None:
                self.v.command(msg["command"], msg["commandId"], self.channel)
            else:
                self.stats["rejected"] += 1
                self.v.events.append({"event": "rejected", "t": time.time(), "command_id": msg["commandId"], "why": why})
        return ("accepted", None) if why is None else ("rejected", why)


class HttpsLink(_Base):
    channel = "https"

    def __init__(self, vehicle: Vehicle, base: str, token: str, jwks: Jwks, commands: bool = True):
        """commands=False: trạm vẫn gửi telemetry nhưng không nhận lệnh (kênh lệnh của khách hỏng)."""
        super().__init__(vehicle)
        self.base, self.h, self.jwks = base, {"Authorization": f"Bearer {token}"}, jwks
        self.q: queue.Queue = queue.Queue()
        self.after = 0
        self.threads = [threading.Thread(target=self._send, daemon=True)]
        if commands:
            self.threads.append(threading.Thread(target=self._poll, daemon=True))
        [t.start() for t in self.threads]

    def telemetry(self, t_wall: float) -> None:
        self.q.put(self.v.sample(t_wall))

    def _send(self):
        c = httpx.Client(base_url=self.base, headers=self.h, timeout=10)
        while not self.stop.is_set():
            batch = [self.q.get()]
            while not self.q.empty() and len(batch) < 20:
                batch.append(self.q.get_nowait())
            batch = [x for x in batch if x is not None]
            if not batch:
                return
            try:
                r = c.post(f"/telemetry/v1/flights/{self.v.flight_id}/samples", json={"samples": batch})
                self.stats["sent"] += len(batch) if r.status_code == 202 else 0
                if r.status_code != 202:
                    self.stats["errors"] += 1
            except httpx.HTTPError:
                self.stats["errors"] += 1

    def _poll(self):
        c = httpx.Client(base_url=self.base, headers=self.h, timeout=30)
        while not self.stop.is_set():
            try:
                r = c.get(f"/telemetry/v1/flights/{self.v.flight_id}/commands", params={"after": self.after, "wait": 20})
                if r.status_code != 200:
                    self.stats["errors"] += 1
                    time.sleep(1)
                    continue
                for msg in r.json()["items"]:
                    self.after = max(self.after, msg["seq"])
                    if msg["commandId"] in self.seen:
                        continue
                    result, why = self._on_command(msg, self.jwks)
                    a = c.post(f"/telemetry/v1/flights/{self.v.flight_id}/commands/{msg['commandId']}/ack",
                               json={"result": result, **({"detail": why} if why else {})})
                    self.stats["acks"] += a.status_code == 200
            except httpx.HTTPError:
                self.stats["errors"] += 1
                time.sleep(0.5)

    def close(self):
        self.stop.set()
        self.q.put(None)


class MqttLink(_Base):
    channel = "mqtt"

    def __init__(self, vehicle: Vehicle, host: str, port: int, jwks: Jwks):
        import paho.mqtt.client as mqtt
        super().__init__(vehicle)
        self.jwks = jwks
        self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"twin5-{uuid.uuid4().hex[:6]}", protocol=mqtt.MQTTv5)
        self.c.on_message = self._msg
        ready = threading.Event()
        self.c.on_subscribe = lambda *a, **k: ready.set()
        self.c.connect(host, port)
        self.c.loop_start()
        self.c.subscribe(f"b1/v1/commands/{vehicle.flight_id}", qos=1)
        ready.wait(5)

    def _msg(self, _c, _u, m):
        if m.topic.endswith("/ack"):
            return
        msg = json.loads(m.payload)
        result, why = self._on_command(msg, self.jwks)
        self.c.publish(f"b1/v1/commands/{self.v.flight_id}/ack",
                       json.dumps({"commandId": msg["commandId"], "result": result, **({"detail": why} if why else {})}), qos=1)
        self.stats["acks"] += 1

    def telemetry(self, t_wall: float) -> None:
        self.c.publish(f"b1/v1/telemetry/{self.v.flight_id}", json.dumps(self.v.sample(t_wall)), qos=1)
        self.stats["sent"] += 1

    def close(self):
        self.c.loop_stop()
        self.c.disconnect()


class MavlinkLink(_Base):
    channel = "mavlink"

    def __init__(self, vehicle: Vehicle, host: str, port: int, sysid: int, key: bytes):
        super().__init__(vehicle)
        self.addr, self.sysid, self.key = (host, port), sysid, key
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", 0))
        self.sock.settimeout(0.5)
        self.seq, self.n = 0, 0
        self.sts = int((time.time() - 1420070400) * 100_000)
        self.boot0 = time.time() - 300.0
        self.last_mode: str | None = None
        self.bad = 0
        threading.Thread(target=self._recv, daemon=True).start()

    def _enc(self, msgid: int, vals: tuple) -> bytes:
        self.seq = (self.seq + 1) % 256
        self.sts = max(self.sts + 1, int((time.time() - 1420070400) * 100_000))
        return mv.encode(msgid, vals, sysid=self.sysid, compid=1, seq=self.seq, key=self.key, link_id=1, sign_timestamp=self.sts)

    def telemetry(self, t_wall: float) -> None:
        s = self.v.snapshot()
        boot = int((t_wall - self.boot0) * 1000)
        base = (128 if s["armed"] else 0) | 4 | 1
        buf = b""
        if self.n % 10 == 0 or s["mode"] != self.last_mode:  # nhịp tim 1 Hz, và ngay khi đổi chế độ như ArduPilot
            buf += self._enc(0, (MODE_MAV[s["mode"]], 2, 3, base, 4, 3))
            self.last_mode = s["mode"]
        if self.n % 10 == 0:
            buf += self._enc(2, (int(t_wall * 1e6), boot))
            buf += self._enc(1, (1, 1, 1, 300, 46500, 120, 0, 0, 0, 0, 0, 0, int(s["battery"])))
            buf += self._enc(24, (int(t_wall * 1e6), int(s["lat"] * 1e7), int(s["lon"] * 1e7), int((s["alt"] + TERRAIN_M) * 1000),
                                  80, 110, int(s["gs"] * 100), int(s["heading"] * 100), 3, 17))
        vn, ve = s["vy"], s["vx"]  # UTM: y bắc, x đông
        buf += self._enc(33, (boot, int(s["lat"] * 1e7), int(s["lon"] * 1e7), int((s["alt"] + TERRAIN_M) * 1000), int(s["alt"] * 1000),
                              int(vn * 100), int(ve * 100), int(-s["vz"] * 100), int(s["heading"] * 100)))
        self.sock.sendto(buf, self.addr)
        self.n += 1
        self.stats["sent"] += 1

    def _recv(self):
        while not self.stop.is_set():
            try:
                data, _ = self.sock.recvfrom(4096)
            except (TimeoutError, OSError):
                continue
            frames, bad = mv.decode(data, {250: self.key})
            self.bad += bad
            for f in frames:
                if f.name != "COMMAND_LONG":
                    continue
                fl = f.fields()
                ok = f.signed and f.signature_ok and fl["target_system"] == self.sysid and fl["command"] in MAV_KIND
                kind = MAV_KIND.get(fl["command"])
                cid = f"mav-{kind}"
                if ok and kind and (self.v.mode != KIND_MODE[kind]) and cid not in self.seen:
                    self.seen.add(cid)
                    self.stats["commands"] += 1
                    self.v.command(kind, cid, "mavlink")
                elif not ok:
                    self.stats["rejected"] += 1
                self.sock.sendto(self._enc(77, (fl["command"], 0 if ok else 2, 0, 0, 250, 190)), self.addr)
                self.stats["acks"] += 1

    def close(self):
        self.stop.set()
        self.sock.close()


class Fleet:
    """Chạy động học và gửi telemetry 10 Hz theo đồng hồ thật cho mọi phương tiện trong một luồng."""

    def __init__(self, rate: float = 10.0):
        self.items: list[tuple[Vehicle, _Base]] = []
        self.extra: list[tuple[Vehicle, object]] = []  # kênh phụ của cùng phương tiện, ví dụ thiết bị Network Remote ID
        self.rate, self.stop = rate, threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def add(self, v: Vehicle, link: _Base) -> None:
        self.items.append((v, link))

    def attach(self, v: Vehicle, link) -> None:
        """Thêm một kênh phụ cho phương tiện đã add (không chạy động học lần nữa)."""
        self.extra.append((v, link))

    def start(self):
        self.thread.start()

    def _run(self):
        dt_s, k, t0 = 1.0 / self.rate, 0, time.time()
        while not self.stop.is_set():
            t = t0 + k * dt_s
            lag = t - time.time()
            if lag > 0:
                time.sleep(lag)
            for v, link in list(self.items):
                v.step(dt_s, t)
                if v.armed or v.track and t - next((e["t"] for e in v.events if e["event"] == "landed"), t) < 11:
                    try:
                        link.telemetry(t)
                    except Exception:  # noqa: BLE001
                        link.stats["errors"] += 1
            for v, link in list(self.extra):
                if v.armed:
                    try:
                        link.telemetry(t)
                    except Exception:  # noqa: BLE001
                        link.stats["errors"] += 1
            k += 1

    def close(self):
        self.stop.set()
        self.thread.join(timeout=5)
        for _, link in [*self.items, *self.extra]:
            link.close()
