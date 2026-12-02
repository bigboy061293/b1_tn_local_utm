"""AT-09 trên bản sao số: các mức suy giảm L1–L4 đúng bảng Mục 8.4.

Đặc tả B1 v0.1, Mục 10.2 bước 7: "AT-09 qua; có số đo độ trễ thực tế". Kịch bản này chạy phần AT-09 trên bản sao số; số đo
độ trễ thực tế lấy ở lần thử thực địa 1 trạm RIS (docs/field-test). Công cụ tự khởi động B1 (để làm hỏng và chạy lại khi thử L3),
năm phần mềm tại trạm (`edge.agent.StationAgent`, mỗi trạm một màn hình tối thiểu) và một chuyến của bản sao số đang bay ở Khối 1.

- **L1** RIS-3 mất cáp quang, chạy 4G/5G: B1 hiện L1, trạm nhận và áp chính sách (video 1080p ≤2 Mbit/s), dữ liệu an toàn vẫn
  tới, đo băng thông dữ liệu an toàn so với 0,15 Mbit/s; bản đồ hiện trạng thái.
- **L4** RIS-1 mất điện lưới, chạy bộ lưu điện: tắt camera và giám sát phổ (luồng phổ bị bỏ tại trạm), dữ liệu an toàn vẫn tới;
  lưu điện còn ít hơn thời gian bay còn lại thì cảnh báo chuyến trong chặng; đủ thì hết cảnh báo.
- **L2** RIS-2 mất điện và đường truyền: khoá xếp lịch chuyến mới qua Khối 1, 2 (yêu cầu bị giữ, lý do STATION_DOWN), cảnh báo
  chuyến đang bay; trạm có lại điện thì mở khoá, hết cảnh báo, kỳ xếp lịch sau xếp được.
- **L3** máy chủ trung tâm hỏng (giết tiến trình B1): không xếp lịch được; các trạm vẫn ghi; màn hình tối thiểu tại trạm vẫn
  có vết ADS-B, Remote ID; B1 chạy lại thì trạm gửi bù, đủ số bản ghi, giữ nhãn thời gian gốc.

    source env (B1_DATABASE_URL, B1_JWKS_FILE, B1_OIDC_ISSUER, ...) && python tools/at_step7_twin.py --port 8011 --ui
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

import httpx
import sqlalchemy as sa

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from b1.identity.roles import Role  # noqa: E402
from edge.agent import EdgeUI, StationAgent, iso  # noqa: E402
from tools.at_step3_twin import B1, onboard  # noqa: E402
from tools.at_step4_twin import CHECK, LiveListener, simple_sample, token, ts  # noqa: E402
from tools.dev_token import ISSUER  # noqa: E402

STATIONS = ("RIS-1", "RIS-2", "RIS-3", "RIS-4", "RIS-5")
ICAO = "888777"


class Listener(LiveListener):
    """Luồng bản đồ trực tiếp; đứt khi B1 bị giết ở bài L3 là bình thường."""

    def run(self):
        try:
            super().run()
        except httpx.HTTPError:
            pass


def log(*x):
    print(dt.datetime.now().strftime("%H:%M:%S"), *x, file=sys.stderr, flush=True)


def wait(cond, timeout: float, step: float = 0.2):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        v = cond()
        if v:
            return round(time.monotonic() - t0, 2)
        time.sleep(step)
    return None


class Server:
    """B1 chạy như một tiến trình riêng để làm hỏng (SIGKILL) và chạy lại."""

    def __init__(self, port: int, logdir: pathlib.Path):
        self.port, self.logdir, self.p, self.n = port, logdir, None, 0
        self.base = f"http://127.0.0.1:{port}"

    def start(self) -> float:
        self.n += 1
        t0 = time.monotonic()
        self.p = subprocess.Popen([sys.executable, "-m", "uvicorn", "--factory", "b1.app:create_app", "--port", str(self.port),
                                   "--log-level", "warning"], cwd=ROOT, env={**os.environ},
                                  stdout=open(self.logdir / f"b1-{self.n}.log", "w"), stderr=subprocess.STDOUT)
        ok = wait(lambda: self._up(), 60, 0.25)
        if ok is None:
            raise RuntimeError("B1 không chạy lên")
        return round(time.monotonic() - t0, 2)

    def _up(self) -> bool:
        try:
            return httpx.get(f"{self.base}/v1/disclaimers", timeout=1).status_code < 500
        except httpx.HTTPError:
            return False

    def kill(self) -> None:
        self.p.kill()
        self.p.wait(10)

    def stop(self) -> None:
        if self.p and self.p.poll() is None:
            self.p.terminate()
            try:
                self.p.wait(15)
            except subprocess.TimeoutExpired:
                self.p.kill()


class Sensors(threading.Thread):
    """Cảm biến giả lập của một trạm: ADS-B một tàu bay, Remote ID của chuyến, thời tiết, giám sát phổ."""

    def __init__(self, agent: StationAgent, uas: str, pos):
        super().__init__(daemon=True)
        self.ag, self.uas, self.pos, self.stop = agent, uas, pos, threading.Event()
        self.n = {"adsb": 0, "rid": 0, "weather": 0, "spectrum": 0, "spectrum_dropped": 0}

    def run(self):
        from tests.conftest import corridor_point
        i = 0
        while not self.stop.is_set():
            t = time.time()
            ti = iso(t)
            lon, lat = corridor_point(8.0 + (i % 400) * 0.03)
            if self.ag.record({"stream": "adsb", "time": {"tSource": ti, "tStation": ti}, "icao24": ICAO, "callsign": "VNA777",
                               "position": {"lat": round(lat, 6), "lon": round(lon, 6)}, "altitude": {"value": 1500.0, "reference": "AMSL"},
                               "groundSpeed": 70.0, "track": 318.0, "signalDbm": -70.0}):
                self.n["adsb"] += 1
            p = self.pos()
            if p and self.ag.record({"stream": "rid", "time": {"tSource": ti, "tStation": ti}, "transport": "bt5_long_range",
                                     "uasId": self.uas, "uasIdType": "serial", "position": {"lat": round(p[1], 7), "lon": round(p[0], 7)},
                                     "altitude": {"value": 100, "reference": "AGL"}, "signalDbm": -80.0}):
                self.n["rid"] += 1
            if i % 20 == 0 and self.ag.record({"stream": "weather", "time": {"tStation": ti}, "kind": "measured", "windSpeedMs": 4.0,
                                               "windGustMs": 6.0, "heightAglM": 10}):
                self.n["weather"] += 1
            if i % 4 == 0:
                ok = self.ag.record({"stream": "spectrum", "time": {"tStation": ti}, "bandMhz": [2400, 2483.5], "peakDbm": -60})
                self.n["spectrum" if ok else "spectrum_dropped"] += 1
            i += 1
            self.stop.wait(0.5)


class Flight(threading.Thread):
    """Chuyến của bản sao số bay quanh km 3 (Khối 1), gửi telemetry I-07 2 Hz khi B1 chạy."""

    def __init__(self, b1: B1, fid: str, uas: str, tok: str):
        super().__init__(daemon=True)
        self.b1, self.fid, self.uas, self.tok, self.stop, self.km = b1, fid, uas, tok, threading.Event(), 2.5
        self.sent = self.failed = 0
        self.lonlat = None

    def run(self):
        from tests.conftest import corridor_point
        c = httpx.Client(base_url=self.b1.base, timeout=2, headers={"Authorization": f"Bearer {self.tok}"})
        n = 0
        while not self.stop.is_set():
            km = 2.5 + 0.5 * ((n % 200) / 100 if n % 200 < 100 else 2 - (n % 200) / 100)
            s = simple_sample(self.fid, self.uas, time.time(), [], km)
            self.lonlat = corridor_point(km)
            try:
                r = c.post(f"/telemetry/v1/flights/{self.fid}/samples", json={"samples": [s]})
                self.sent += r.status_code == 202
            except httpx.HTTPError:
                self.failed += 1
            n += 1
            self.stop.wait(0.5)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8011)
    ap.add_argument("--outage", type=float, default=30.0, help="số giây B1 hỏng khi thử L3")
    ap.add_argument("--ui", action="store_true")
    ap.add_argument("--out", default="docs/acceptance/step7")
    a = ap.parse_args()
    tag = os.urandom(3).hex()
    work = pathlib.Path(tempfile.mkdtemp(prefix="at7-"))
    img = ROOT / "docs/img"
    srv = Server(a.port, work)
    t_start = dt.datetime.now(dt.timezone.utc)
    res: dict = {"run": {"started_at": t_start.isoformat(), "base": srv.base, "outage_s": a.outage}}
    srv.start()
    b1 = B1(srv.base)
    eng = sa.create_engine(os.environ["B1_DATABASE_URL"])

    # Chuẩn bị
    admin = f"at7-admin-{tag}"
    subprocess.run([sys.executable, "-m", "b1.admin", "bootstrap", "--issuer", ISSUER, "--subject", admin, "--name", "Quản trị AT-09"],
                   check=True, cwd=ROOT, env={**os.environ}, capture_output=True)
    corridor = b1.ok("POST", "/v1/organizations", admin, json={"name": f"Hành lang bước 7 {tag}", "kind": "corridor"}).json()["id"]
    staff = {}
    for role in (Role.CORRIDOR_HEAD, Role.DUTY_SAFETY_OFFICER, Role.FLIGHT_TEST_TECHNICIAN, Role.AUDITOR):
        sub = f"at7-{role.value}-{tag}"
        b1.ok("POST", "/v1/users", admin, json={"issuer": ISSUER, "subject": sub, "display_name": role.value, "org_id": corridor,
                                                 "roles": [role.value]})
        staff[role] = sub
    head, dso, tech, aud = (staff[r] for r in (Role.CORRIDOR_HEAD, Role.DUTY_SAFETY_OFFICER, Role.FLIGHT_TEST_TECHNICIAN, Role.AUDITOR))
    st_tok = {}
    for sid in STATIONS:
        sub = f"at7-{sid.lower()}-{tag}"
        b1.ok("POST", "/v1/users", admin, json={"issuer": ISSUER, "subject": sub, "display_name": f"Máy tính trạm {sid}",
                                                 "org_id": corridor, "roles": ["ris_station"]})
        st_tok[sid] = token(sub, mfa=False, station_id=sid)
    o = onboard(b1, admin, head, tech, tag)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    live = [x for x in b1.ok("GET", "/v1/airspace/activations", head).json()["items"] if x["block_id"] == "block-1"
            and x["state"] == "active" and ts(x["ends_at"]) > time.time() + 2.5 * 3600]
    if not live:
        act = b1.ok("POST", "/v1/airspace/activations", head, json={"block_id": "block-1", "starts_at": (now - dt.timedelta(minutes=5)).isoformat(),
                                                                    "ends_at": (now + dt.timedelta(hours=3)).isoformat()}).json()
        sha = b1.ok("GET", f"/v1/airspace/activations/{act['id']}/package", head).headers["X-Package-SHA256"]
        b1.ok("POST", f"/v1/airspace/activations/{act['id']}/coordination", head, json={
            "result": "approved", "package_sha256": sha, "reference": f"CV-AT7-{tag}", "counterpart": "Bản sao số (giả lập I-05)"})
        b1.ok("POST", f"/v1/airspace/activations/{act['id']}/activate", head)
    out = subprocess.run([sys.executable, "-m", "b1.admin", "twin-flight", "--uas-id", o["uas_id"], "--customer-id", o["customer_id"],
                          "--block", "block-1", "--start-in-min", "2", "--minutes", "120"], check=True, cwd=ROOT,
                         env={**os.environ, "B1_ALLOW_TWIN_TOOLS": "1"}, capture_output=True, text=True)
    fid = out.stdout.strip().splitlines()[-1]
    b1.ok("POST", f"/v1/flights/{fid}/takeoff-clearance", dso, json={**CHECK, "confirm": True})
    flight = Flight(b1, fid, o["uas_id"], token(o["customer"], scope="telemetry:write"))
    flight.start()
    agents, uis, sensors = {}, {}, {}
    for sid in STATIONS:
        ag = StationAgent(sid, srv.base, (lambda t=st_tok[sid]: t), str(work / f"{sid}.db"), policy_every_s=2.0, status_every_s=1.0)
        agents[sid], uis[sid] = ag.start(), EdgeUI(ag)
        sensors[sid] = Sensors(ag, o["uas_id"], lambda: flight.lonlat)
        sensors[sid].start()
    lis = Listener(srv.base, dso)
    lis.start()
    assert lis.ready.wait(10), "không nối được luồng bản đồ trực tiếp"
    (ROOT / ".dev").mkdir(exist_ok=True)
    tokf = ROOT / ".dev" / "at7-ui.tok"
    tokf.write_text(token(aud))

    def deg() -> dict:
        return b1.ok("GET", "/v1/surveillance/degradation", aud).json()

    def st(sid: str) -> dict:
        return {x["station_id"]: x for x in deg()["stations"]}[sid]

    def flight_alerts(kind: str, subject: str | None = None) -> list[dict]:
        items = b1.ok("GET", "/v1/alerts", aud, params={"flight_id": fid, "kind": kind, "open": "true"}).json()["items"]
        return [x for x in items if subject is None or x.get("subject") == subject]

    def raised_at(kind: str, after: float, subject: str) -> float | None:
        """Giờ màn hình vận hành (luồng bản đồ trực tiếp) nhận cảnh báo; chờ tối đa 5 giây."""
        def find():
            return next((t for t, e in list(lis.alerts) if e["kind"] in ("alert.raised", "alert.escalated")
                         and e["alert"]["kind"] == kind and e["alert"].get("subject") == subject and t >= after), None)
        wait(find, 5, 0.1)
        return find()

    ok_l0 = wait(lambda: all(x["level"] == "L0" for x in deg()["stations"])
                 and b1.ok("GET", f"/v1/flights/{fid}", aud).json()["state"] == "airborne", 60)
    log("chuẩn bị xong", ok_l0)
    res["setup"] = {"flight_id": fid, "all_l0_and_airborne_s": ok_l0}

    # ---------- L1 ----------
    t = time.time()
    agents["RIS-3"].set_link("cellular")
    l1_level = wait(lambda: st("RIS-3")["level"] == "L1", 20)
    l1_applied = wait(lambda: st("RIS-3")["policy_applied"] is True, 20)
    time.sleep(10)  # đủ cửa sổ đo băng thông dữ liệu an toàn
    s3 = st("RIS-3")
    live_snap = b1.ok("GET", "/v1/live", aud).json()
    adsb_l1 = [x for x in b1.ok("GET", "/v1/surveillance/tracks", aud).json()["adsb"] if x["key"] == ICAO]
    res["L1"] = {"station": "RIS-3", "b1_shows_L1_s": l1_level, "policy_applied_s": (round(l1_level + l1_applied, 2) if l1_level and l1_applied else None),
                 "policy": s3["policy"], "station_reports": {k: s3[k] for k in ("video_mode", "safety_kbps", "applied_version")},
                 "video_kbps_reported": (agents["RIS-3"].status_record()["videoKbps"]),
                 "map_station": {x["station_id"]: x for x in live_snap["stations"]}["RIS-3"].get("level"),
                 "safety_data_live": bool(adsb_l1) and "RIS-3" in adsb_l1[0].get("stations", ["RIS-3"]),
                 "safety_kbps_limit": 150.0}
    res["L1"]["pass"] = bool(l1_level and l1_applied and s3["video_mode"] == "1080p" and s3["policy"]["video"]["maxKbps"] <= 2000
                             and s3["safety_kbps"] is not None and s3["safety_kbps"] <= 150 and res["L1"]["map_station"] == "L1"
                             and s3["policy"]["safety"]["cut"] is False)
    log("L1", res["L1"]["pass"])

    # ---------- L4 ----------
    t = time.time()
    agents["RIS-1"].set_power("ups", 30)
    l4_level = wait(lambda: st("RIS-1")["level"] == "L4", 20)
    l4_applied = wait(lambda: st("RIS-1")["policy_applied"] is True, 20)
    warn = wait(lambda: flight_alerts("SEGMENT_DEGRADED", "RIS-1:ups"), 20)
    warn_lat = raised_at("SEGMENT_DEGRADED", t, "RIS-1:ups")
    drop0 = sensors["RIS-1"].n["spectrum_dropped"]
    adsb0 = sensors["RIS-1"].n["adsb"]
    time.sleep(6)
    s1 = st("RIS-1")
    recs = b1.ok("GET", "/v1/surveillance/stations", aud).json()["items"]
    agents["RIS-1"].set_power("ups", 180)
    cleared = wait(lambda: not flight_alerts("SEGMENT_DEGRADED", "RIS-1:ups"), 20)
    res["L4"] = {"station": "RIS-1", "b1_shows_L4_s": l4_level, "policy_applied_s": l4_applied, "policy": s1["policy"],
                 "station_reports": {k: s1[k] for k in ("camera_on", "spectrum_on", "video_mode", "ups_minutes_left", "safety_kbps")},
                 "spectrum_dropped_at_station": sensors["RIS-1"].n["spectrum_dropped"] - drop0,
                 "safety_records_still_sent": sensors["RIS-1"].n["adsb"] - adsb0,
                 "ups_short_warning_s": warn, "ups_short_warning_latency_s": round(warn_lat - t, 2) if warn_lat else None,
                 "warning_cleared_when_ups_180min_s": cleared,
                 "ups_2h_note": "Thời gian lưu điện ≥2 giờ là cỡ phần cứng của trạm, đo ở thử thực địa (docs/field-test)."}
    res["L4"]["pass"] = bool(l4_level and l4_applied and s1["camera_on"] is False and s1["spectrum_on"] is False
                             and res["L4"]["spectrum_dropped_at_station"] > 0 and res["L4"]["safety_records_still_sent"] > 0
                             and warn and cleared)
    log("L4", res["L4"]["pass"])
    del recs

    # ---------- L2 ----------
    b1.ok("PUT", "/v1/scheduling/params/open_blocks", head, json={"value": ["block-1", "block-2", "block-3", "block-4"]})
    day = (dt.datetime.now(dt.timezone(dt.timedelta(hours=7))).date() + dt.timedelta(days=10)).isoformat()
    t = time.time()
    agents["RIS-2"].set_power("down")
    l2_level = wait(lambda: st("RIS-2")["level"] == "L2", 30)
    d = deg()
    seg_warn = wait(lambda: flight_alerts("SEGMENT_DEGRADED", "RIS-2"), 20)
    seg_lat = raised_at("SEGMENT_DEGRADED", t, "RIS-2")
    req = b1.ok("POST", "/v1/scheduling/requests", o["customer"], json={
        "aircraft_id": o["aircraft_id"], "pilot_id": o["pilot_id"], "priority_group": 3, "bvlos": True, "block_ids": ["block-2"],
        "items": [{"day": day, "slot": 0}]}).json()
    run1 = b1.ok("POST", "/v1/scheduling/runs", head).json()
    item1 = b1.ok("GET", f"/v1/scheduling/requests/{req['id']}", o["customer"]).json()["items"][0]
    ui_ops = None
    if a.ui:
        p = subprocess.run(["node", "tools/at_step7_ui.js", "ops", srv.base, str(tokf), str(img / "ops-live-degraded.png"),
                            "Khoá xếp lịch chuyến mới"], cwd=ROOT, capture_output=True, text=True, timeout=120)
        ui_ops = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {"error": p.stderr[-500:]}
        if ui_ops.get("text"):
            tx = ui_ops.pop("text")
            ui_ops["shows"] = {w: w in tx for w in ("Khoá xếp lịch chuyến mới", "L2 mất trạm", "L1 4G/5G", "L4 lưu điện", "video 1080p",
                                                    "camera tắt", "Chặng suy giảm")}
    agents["RIS-2"].set_power("grid")
    unlock = wait(lambda: deg()["locked_blocks"] == {}, 20)
    seg_clear = wait(lambda: not flight_alerts("SEGMENT_DEGRADED", "RIS-2"), 20)
    run2 = b1.ok("POST", "/v1/scheduling/runs", head).json()
    item2 = b1.ok("GET", f"/v1/scheduling/requests/{req['id']}", o["customer"]).json()["items"][0]
    res["L2"] = {"station": "RIS-2", "b1_shows_L2_s": l2_level, "locked_blocks": d["locked_blocks"], "corridor_level": d["corridor_level"],
                 "airborne_warning_s": seg_warn, "airborne_warning_latency_s": round(seg_lat - t, 2) if seg_lat else None,
                 "schedule_while_down": {"item_status": item1["status"], "reason": item1.get("last_reason"),
                                         "decision": [x for x in run1["decisions"] if x.get("request_id") == req["id"] or x.get("queue_no") == req["queue_no"]]},
                 "unlock_after_restore_s": unlock, "warning_cleared_s": seg_clear, "schedule_after_restore": item2["status"],
                 "ui": ui_ops}
    del run2
    res["L2"]["pass"] = bool(l2_level and set(d["locked_blocks"]) == {"block-1", "block-2"} and seg_warn
                             and item1["status"] == "requested" and item1.get("last_reason") == "STATION_DOWN"
                             and unlock is not None and seg_clear is not None and item2["status"] == "scheduled")
    log("L2", res["L2"]["pass"])
    agents["RIS-3"].set_link("fiber")
    agents["RIS-1"].set_power("grid")
    wait(lambda: all(x["level"] == "L0" for x in deg()["stations"]), 30)

    # ---------- L3 ----------
    time.sleep(3)
    sent0 = {sid: ag.backfill_total for sid, ag in agents.items()}
    srv.kill()
    t_kill = time.time()
    log("B1 đã bị giết")
    try:
        httpx.post(f"{srv.base}/v1/scheduling/runs", timeout=2)
        sched_down = "B1 vẫn trả lời"
    except httpx.HTTPError as e:
        sched_down = f"không xếp lịch được: {type(e).__name__}"
    time.sleep(a.outage)
    edge = {}
    for sid, ui in uis.items():
        s = json.loads(urllib.request.urlopen(ui.url + "api/state", timeout=3).read())
        edge[sid] = {"central_reachable": s["central_reachable"], "buffered_records": s["buffered_records"],
                     "adsb_tracks": len(s["adsb"]), "rid_tracks": len(s["rid"]), "records_last_60s": s["records_last_60s"]}
    ui_edge = None
    if a.ui:
        p = subprocess.run(["node", "tools/at_step7_ui.js", "edge", uis["RIS-3"].url, str(img / "edge-minimal-l3.png")],
                           cwd=ROOT, capture_output=True, text=True, timeout=120)
        ui_edge = json.loads(p.stdout.strip().splitlines()[-1]) if p.stdout.strip() else {"error": p.stderr[-500:]}
        ui_edge.pop("text", None)
    buffered = {sid: ag.store.pending() for sid, ag in agents.items()}
    restart_s = srv.start()
    t_up = time.time()
    drained = wait(lambda: all(ag.store.pending() < 20 and ag.central_ok for ag in agents.values()), 120)
    time.sleep(3)
    # So bản ghi gửi bù với bộ nhớ trạm
    since = dt.datetime.fromtimestamp(t_up - 1, dt.timezone.utc)  # nhận sau khi B1 chạy lại
    with eng.connect() as c:
        db_bf = dict(c.execute(sa.text("SELECT station_id, count(*) FROM surveillance.record WHERE backfill AND t_receive >= :s "
                                       "GROUP BY station_id"), {"s": since}).all())
        db_ts = {r[0] for r in c.execute(sa.text("SELECT data->'time'->>'tStation' FROM surveillance.record WHERE backfill AND station_id='RIS-3' "
                                                 "AND stream='adsb' AND t_receive >= :s"), {"s": since})}
    import sqlite3
    with sqlite3.connect(work / "RIS-3.db") as c:
        local_ts = {json.loads(b)["time"]["tStation"] for (b,) in c.execute("SELECT body FROM rec WHERE offline=1 AND stream='adsb' AND t_station >= ?",
                                                                            (t_kill - 10,))}
    agent_bf = {sid: ag.backfill_total - sent0[sid] for sid, ag in agents.items()}
    res["L3"] = {"outage_s": round(t_up - t_kill, 1), "scheduling_during_outage": sched_down, "minimal_screens": edge, "ui": ui_edge,
                 "buffered_at_restart": buffered, "b1_restart_s": restart_s, "backfill_drained_s": drained,
                 "backfill_sent_by_station": agent_bf, "backfill_stored_in_b1": db_bf,
                 "ris3_adsb_timestamps": {"at_station": len(local_ts), "in_b1": len(db_ts), "identical": local_ts == db_ts}}
    res["L3"]["pass"] = bool(all(not e["central_reachable"] and e["adsb_tracks"] >= 1 and e["rid_tracks"] >= 1 for e in edge.values())
                             and drained is not None and all(db_bf.get(s, 0) == agent_bf[s] > 0 for s in STATIONS)
                             and local_ts == db_ts and len(local_ts) > 0 and sched_down.startswith("không"))
    log("L3", res["L3"]["pass"])

    # Độ trễ trạm → B1 trên bản sao số (không phải số đo thực địa): 30 giây chạy bình thường sau khi khôi phục
    since = dt.datetime.now(dt.timezone.utc)
    time.sleep(30)
    with eng.connect() as c:
        lat = [float(r[0]) for r in c.execute(sa.text("SELECT extract(epoch FROM t_receive - t_station) * 1000 FROM surveillance.record "
                                               "WHERE NOT backfill AND stream='adsb' AND t_station >= :s"), {"s": since})]
    lat.sort()
    res["station_to_b1_ms_twin"] = {"n": len(lat), "p50": round(lat[len(lat) // 2], 1) if lat else None,
                                    "p95": round(lat[int(0.95 * (len(lat) - 1))], 1) if lat else None,
                                    "note": "Đo trên cùng máy, chưa có đường truyền thật; số đo thực tế lấy ở thử thực địa."}

    for s in sensors.values():
        s.stop.set()
    flight.stop.set()
    for ag in agents.values():
        ag.stop()
    for u in uis.values():
        u.close()
    srv.stop()
    res["run"]["finished_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    res["sensors"] = {sid: s.n for sid, s in sensors.items()}
    res["live_alerts"] = [{"t_rel_s": round(t - t_start.timestamp(), 2), "event": e["kind"], "kind": e["alert"]["kind"],
                           "subject": e["alert"].get("subject"), "flight": e["alert"].get("flight_id") == fid} for t, e in lis.alerts]
    res["flight_telemetry"] = {"sent": flight.sent, "failed_while_b1_down": flight.failed}
    res["pass"] = all(res[k]["pass"] for k in ("L1", "L2", "L3", "L4"))
    outp = ROOT / a.out
    outp.with_suffix(".json").write_text(json.dumps(res, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: res[k]["pass"] for k in ("L1", "L2", "L3", "L4")} | {"pass": res["pass"]}, ensure_ascii=False))
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
