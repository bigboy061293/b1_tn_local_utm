"""Phần mềm tại máy tính trạm RIS (lớp L1, phần tự xây): lưu và chuyển tiếp, áp chính sách cắt giảm, màn hình vận hành tối thiểu.

Đặc tả Mục 8.2, 8.4 và I-06:
- **Lưu tại trạm:** mọi bản ghi đã chuẩn hoá ghi vào SQLite trên ổ của trạm trước khi gửi (giữ `retention_h` giờ, mặc định 72).
  Gửi lên trung tâm theo thứ tự thời gian; không gửi được (mất đường truyền L2, máy chủ trung tâm hỏng L3) thì giữ lại và gửi bù
  (`backfill: true`) với nhãn thời gian gốc khi liên lạc lại.
- **Chính sách cắt giảm:** đọc `GET /ris/v1/stations/{id}/policy` mỗi `policy_every_s` giây và ngay khi đổi đường truyền hoặc
  nguồn; áp theo thứ tự cố định: video trước, giám sát phổ (dữ liệu phụ trợ) sau, không bao giờ cắt dữ liệu an toàn (ADS-B,
  Remote ID, trạng thái, thời tiết). Mất liên lạc với trung tâm thì tự áp theo đường truyền, nguồn tại chỗ (cùng bảng).
  Báo lại phiên bản đã áp trong bản ghi trạng thái.
- **Màn hình vận hành tối thiểu (L3):** `EdgeUI` phục vụ tại trạm một trang và `/api/state` lấy thẳng từ bộ nhớ trạm: vết
  ADS-B, Remote ID gần nhất, trạng thái trạm, số bản ghi chờ gửi, trung tâm có liên lạc không. Không cần máy chủ trung tâm.

Thiết bị thật (bộ thu ADS-B, Remote ID, trạm khí tượng, máy đo phổ, camera, bộ lưu điện) nối vào qua `record()` và `set_link()`,
`set_power()`; trên bản sao số do `twin` cấp dữ liệu giả lập.
"""
from __future__ import annotations

import collections
import datetime as dt
import json
import logging
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

log = logging.getLogger(__name__)

SAFETY = ("adsb", "rid", "status", "weather")
VIDEO_KBPS = {"4k": 25000.0, "1080p": 2000.0, "off": 0.0}


def iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def local_policy(backhaul: str, power: str) -> dict:
    """Chính sách khi không đọc được từ trung tâm: cùng bảng Mục 8.4."""
    if power == "ups":
        return {"version": "local-L4", "level": "L4", "video": {"mode": "off", "maxKbps": 0.0}, "camera": False, "spectrum": False}
    if backhaul == "cellular":
        return {"version": "local-L1", "level": "L1", "video": {"mode": "1080p", "maxKbps": 2000.0}, "camera": True, "spectrum": True}
    return {"version": "local-L0", "level": "L0", "video": {"mode": "4k", "maxKbps": 25000.0}, "camera": True, "spectrum": True}


class LocalStore:
    def __init__(self, path: str):
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS rec (id INTEGER PRIMARY KEY, stream TEXT, key TEXT, t_station REAL, "
                        "body TEXT, sent INTEGER DEFAULT 0, offline INTEGER DEFAULT 0)")
        self.db.execute("CREATE INDEX IF NOT EXISTS rec_unsent ON rec(sent, id)")
        self.lock = threading.Lock()

    def add(self, rec: dict, t_station: float, offline: bool) -> None:
        key = rec.get("icao24") or rec.get("uasId") or ""
        with self.lock:
            self.db.execute("INSERT INTO rec(stream, key, t_station, body, offline) VALUES (?,?,?,?,?)",
                            (rec["stream"], key, t_station, json.dumps(rec, ensure_ascii=False), int(offline)))

    def unsent(self, n: int) -> list[tuple[int, dict, bool]]:
        with self.lock:
            rows = self.db.execute("SELECT id, body, offline FROM rec WHERE sent = 0 ORDER BY id LIMIT ?", (n,)).fetchall()
        return [(i, json.loads(b), bool(o)) for i, b, o in rows]

    def mark_sent(self, ids: list[int]) -> None:
        with self.lock:
            self.db.executemany("UPDATE rec SET sent = 1 WHERE id = ?", [(i,) for i in ids])

    def mark_offline(self) -> None:
        with self.lock:
            self.db.execute("UPDATE rec SET offline = 1 WHERE sent = 0")

    def pending(self) -> int:
        with self.lock:
            return self.db.execute("SELECT count(*) FROM rec WHERE sent = 0").fetchone()[0]

    def latest(self, streams: tuple[str, ...], since: float) -> list[dict]:
        # chỉ ghép số dấu ? theo số luồng, giá trị vẫn truyền bằng tham số
        q = (f"SELECT body FROM rec WHERE id IN (SELECT max(id) FROM rec WHERE stream IN ({','.join('?' * len(streams))}) "  # nosec B608
             "AND t_station >= ? GROUP BY stream, key)")
        with self.lock:
            return [json.loads(b) for (b,) in self.db.execute(q, (*streams, since)).fetchall()]

    def count(self, since: float) -> int:
        with self.lock:
            return self.db.execute("SELECT count(*) FROM rec WHERE t_station >= ?", (since,)).fetchone()[0]

    def prune(self, older_than: float) -> int:
        with self.lock:
            return self.db.execute("DELETE FROM rec WHERE sent = 1 AND t_station < ?", (older_than,)).rowcount


class StationAgent:
    def __init__(self, station_id: str, base_url: str, token, db_path: str, *, verify=True, policy_every_s: float = 5.0,
                 status_every_s: float = 1.0, retention_h: float = 72.0, batch: int = 500, status_extra=None):
        self.sid, self.base, self.token = station_id, base_url.rstrip("/"), token  # token: hàm trả chuỗi token hiện hành
        self.store = LocalStore(db_path)
        self.c = httpx.Client(base_url=self.base, timeout=5.0, verify=verify)  # verify: bool hoặc ssl.SSLContext (mTLS)
        # Thiết bị thật bổ sung vào bản ghi trạng thái: ptpLocked, ptpOffsetNs, storageFreeGb, sensors (edge/sources.py)
        self.status_extra = status_extra
        self.policy_every_s, self.status_every_s, self.retention_s, self.batch = policy_every_s, status_every_s, retention_h * 3600, batch
        self.backhaul, self.power, self.ups_minutes = "fiber", "grid", None
        self.powered = True
        self.policy = local_policy("fiber", "grid")
        self.policy_source = "local"
        self.central_ok: bool | None = None
        self.central_error: str | None = None
        self._safety = collections.deque()  # (đồng hồ, byte)
        self._dropped = collections.Counter()
        self._stop = threading.Event()
        self._wake_policy = threading.Event()
        self._threads: list[threading.Thread] = []
        self.sent_total = self.backfill_total = 0

    # ---------- dữ liệu vào ----------

    def record(self, rec: dict) -> bool:
        """Nhận một bản ghi đã chuẩn hoá từ cảm biến. Trả False khi chính sách đang cắt luồng này (chỉ dữ liệu phụ trợ)."""
        if not self.powered:
            return False
        if rec["stream"] == "spectrum" and not self.policy.get("spectrum", True):
            self._dropped["spectrum"] += 1
            return False
        t = rec.get("time", {}).get("tStation")
        ts = dt.datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp() if t else time.time()
        self.store.add(rec, ts, offline=self.central_ok is False)
        if rec["stream"] in SAFETY:
            self._safety.append((time.monotonic(), len(json.dumps(rec))))
        return True

    def set_link(self, backhaul: str) -> None:
        if backhaul != self.backhaul:
            self.backhaul = backhaul
            self._wake_policy.set()

    def set_power(self, power: str, ups_minutes: float | None = None) -> None:
        self.ups_minutes = ups_minutes
        if power == "down":
            self.powered = False
        elif not self.powered:
            self.powered = True
        if power != self.power:
            self.power = power
            self._wake_policy.set()

    def safety_kbps(self, window_s: float = 10.0) -> float:
        cut = time.monotonic() - window_s
        while self._safety and self._safety[0][0] < cut:
            self._safety.popleft()
        return round(sum(b for _, b in self._safety) * 8 / 1000 / window_s, 2)

    def status_record(self) -> dict:
        v = self.policy["video"]["mode"]
        rec = {"stream": "status", "time": {"tStation": iso(time.time())}, "backhaul": self.backhaul, "power": self.power,
               "ptpLocked": True, "policyVersion": self.policy["version"], "videoMode": v,
               "videoKbps": min(VIDEO_KBPS[v], self.policy["video"]["maxKbps"]), "cameraOn": self.policy["camera"],
               "spectrumOn": self.policy["spectrum"], "safetyKbps": self.safety_kbps(), "bufferedRecords": self.store.pending(),
               "centralReachable": bool(self.central_ok)}
        if self.ups_minutes is not None:
            rec["upsMinutesLeft"] = self.ups_minutes
        if self.status_extra:
            try:
                rec.update(self.status_extra())
            except Exception:  # noqa: BLE001  (một cảm biến lỗi không được làm mất bản ghi trạng thái)
                log.exception("không đọc được trạng thái thiết bị")
        return rec

    # ---------- vòng chạy ----------

    def start(self) -> "StationAgent":
        for fn in (self._forward_loop, self._policy_loop, self._status_loop):
            t = threading.Thread(target=fn, daemon=True, name=f"{self.sid}-{fn.__name__}")
            t.start()
            self._threads.append(t)
        return self

    def stop(self) -> None:
        self._stop.set()
        self._wake_policy.set()
        for t in self._threads:
            t.join(timeout=3)

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token()}"}

    def _link_up(self) -> bool:
        return self.powered and self.backhaul != "down"

    def _set_central(self, ok: bool, err: str | None = None) -> None:
        if ok is False and self.central_ok is not False:
            self.store.mark_offline()
        self.central_ok, self.central_error = ok, err

    def _forward_loop(self) -> None:
        while not self._stop.is_set():
            if not self._link_up():
                self._set_central(False, "mất đường truyền")
                self._stop.wait(0.5)
                continue
            rows = self.store.unsent(self.batch)
            if not rows:
                self._stop.wait(0.1)
                continue
            backfill = any(off for _, _, off in rows)
            try:
                r = self.c.post(f"/ris/v1/stations/{self.sid}/records", headers=self._headers(),
                                json={"records": [b for _, b, _ in rows], "backfill": backfill})
                if r.status_code == 202:
                    self.store.mark_sent([i for i, _, _ in rows])
                    self.sent_total += len(rows)
                    self.backfill_total += len(rows) if backfill else 0
                    self._set_central(True)
                    continue
                if r.status_code == 429:
                    self._stop.wait(1.0)
                    continue
                self._set_central(False, f"trung tâm trả {r.status_code}")
            except httpx.HTTPError as e:
                self._set_central(False, type(e).__name__)
            self._stop.wait(1.0)

    def _policy_loop(self) -> None:
        while not self._stop.is_set():
            pol = None
            if self._link_up():
                try:
                    r = self.c.get(f"/ris/v1/stations/{self.sid}/policy", headers=self._headers())
                    if r.status_code == 200:
                        pol = r.json()
                except httpx.HTTPError:
                    pass
            if pol is not None and pol.get("level") in ("L0", "L1", "L4"):
                # Trung tâm có thể chưa thấy đổi đường truyền, nguồn vừa xảy ra: lấy mức cắt giảm nặng hơn của hai bên.
                loc = local_policy(self.backhaul, self.power)
                heavier = {"L0": 0, "L1": 1, "L4": 2}
                self.policy, self.policy_source = (pol, "central") if heavier[pol["level"]] >= heavier[loc["level"]] else (loc, "local")
            else:
                self.policy, self.policy_source = local_policy(self.backhaul, self.power), "local"
            self._wake_policy.wait(self.policy_every_s)
            self._wake_policy.clear()

    def _status_loop(self) -> None:
        last_prune = 0.0
        while not self._stop.is_set():
            if self.powered:
                self.record(self.status_record())
            if time.monotonic() - last_prune > 60:
                last_prune = time.monotonic()
                self.store.prune(time.time() - self.retention_s)
            self._stop.wait(self.status_every_s)

    # ---------- màn hình tối thiểu ----------

    def state(self) -> dict:
        now = time.time()
        return {"station_id": self.sid, "at": iso(now), "central_reachable": self.central_ok, "central_error": self.central_error,
                "buffered_records": self.store.pending(), "backhaul": self.backhaul, "power": self.power,
                "ups_minutes_left": self.ups_minutes, "policy": self.policy, "policy_source": self.policy_source,
                "safety_kbps": self.safety_kbps(), "dropped": dict(self._dropped),
                "adsb": self.store.latest(("adsb",), now - 30), "rid": self.store.latest(("rid",), now - 30),
                "weather": (self.store.latest(("weather",), now - 600) or [None])[-1], "records_last_60s": self.store.count(now - 60)}


PAGE = """<!doctype html><html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Trạm {sid}</title><style>body{{font:14px system-ui,sans-serif;margin:16px;background:#f6f7f9;color:#1d2733}}
.bad{{background:#fde8e6;color:#8e1c12;padding:8px;border-radius:6px}}.ok{{background:#e6f4ea;color:#1d6b35;padding:8px;border-radius:6px}}
table{{border-collapse:collapse;width:100%;background:#fff}}td,th{{border-bottom:1px solid #dde2e8;padding:4px 6px;text-align:left}}
</style></head><body><h1>Màn hình tối thiểu – trạm {sid}</h1><p>Dữ liệu lấy thẳng từ bộ nhớ của trạm, chạy được khi máy chủ trung tâm
hỏng (Mục 8.4, L3). Không xếp lịch, không ra lệnh từ màn hình này.</p><div id="c"></div><h2>ADS-B</h2><table id="a"></table>
<h2>Remote ID</h2><table id="r"></table><script>
const e=s=>String(s??"").replace(/[&<>]/g,c=>({{"&":"&amp;","<":"&lt;",">":"&gt;"}}[c]));
async function f(){{const s=await (await fetch("api/state")).json();
document.getElementById("c").innerHTML=`<div class="${{s.central_reachable?"ok":"bad"}}" id="central">${{s.central_reachable?"Trung tâm liên lạc được":"Không liên lạc được trung tâm: "+e(s.central_error)}};
${{s.buffered_records}} bản ghi chờ gửi bù; đường truyền ${{e(s.backhaul)}}, nguồn ${{e(s.power)}}; chính sách ${{e(s.policy.level)}} (${{e(s.policy_source)}})</div>`;
document.getElementById("a").innerHTML="<tr><th>ICAO</th><th>Hô hiệu</th><th>Vĩ độ</th><th>Kinh độ</th><th>Độ cao</th><th>Giờ trạm</th></tr>"+s.adsb.map(x=>`<tr><td>${{e(x.icao24)}}</td><td>${{e(x.callsign)}}</td><td>${{x.position.lat}}</td><td>${{x.position.lon}}</td><td>${{x.altitude.value}} ${{e(x.altitude.reference)}}</td><td>${{e(x.time.tStation)}}</td></tr>`).join("");
document.getElementById("r").innerHTML="<tr><th>UAS ID</th><th>Vĩ độ</th><th>Kinh độ</th><th>Độ cao</th><th>Giờ trạm</th></tr>"+s.rid.map(x=>`<tr class="rid"><td>${{e(x.uasId)}}</td><td>${{x.position?.lat}}</td><td>${{x.position?.lon}}</td><td>${{x.altitude?.value}} ${{e(x.altitude?.reference)}}</td><td>${{e(x.time.tStation)}}</td></tr>`).join("");}}
f();setInterval(f,1000);</script></body></html>"""


class EdgeUI:
    """Màn hình vận hành tối thiểu tại trạm (HTTP thuần, không phụ thuộc trung tâm)."""

    def __init__(self, agent: StationAgent, host: str = "127.0.0.1", port: int = 0):
        ag = agent

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # noqa: D401
                pass

            def do_GET(self):  # noqa: N802
                if self.path.startswith("/api/state"):
                    body, ctype = json.dumps(ag.state(), ensure_ascii=False).encode(), "application/json"
                elif self.path in ("/", "/index.html"):
                    body, ctype = PAGE.format(sid=ag.sid).encode(), "text/html; charset=utf-8"
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer((host, port), H)
        self.url = f"http://{host}:{self.httpd.server_address[1]}/"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.httpd.shutdown()
