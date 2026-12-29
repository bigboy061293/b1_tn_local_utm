"""Thế giới mô phỏng cho video hướng dẫn sử dụng B1 (docs/huong-dan-su-dung/).

Chạy một B1 đang hoạt động (cùng điều kiện như các bài chạy bản sao số), rồi mở một máy chủ điều khiển nhỏ trên
http://127.0.0.1:9100 để tools/tutorial/record.js gọi theo kịch bản: chuẩn bị tài khoản, trạm RIS ảo, phương tiện bay của bản
sao số, và các tình huống (tàu bay có người lái tới gần, Remote ID lạ, lệch tuyến, sắp chạm ranh, trạm suy giảm, hạ cánh).

Mỗi thao tác mà giao diện chưa có (cán bộ xác nhận giấy tờ, chạy xếp lịch, cho phép cất cánh) gọi thật vào API của B1 và
trả lại yêu cầu, phản hồi để video hiện đúng những gì B1 trả.

    B1_DATABASE_URL=... B1_JWKS_FILE=.dev/jwks.json B1_OIDC_ISSUER=https://idp.b1.local/realms/b1 B1_RECORDS_SETTLE_S=5 \\
      uvicorn --factory b1.app:create_app --port 8011
    python tools/tutorial/world.py --base http://localhost:8011
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from b1.identity.roles import Role  # noqa: E402
from edge.agent import StationAgent, iso  # noqa: E402
from tools.at_step3_twin import B1  # noqa: E402
from tools.at_step4_twin import CHECK, token  # noqa: E402
from tools.at_step5_twin import pt  # noqa: E402
from tools.dev_token import ISSUER  # noqa: E402
from twin import sim  # noqa: E402
from twin.vehicle import Fleet, HttpsLink, Jwks, Vehicle  # noqa: E402

TZ = dt.timezone(dt.timedelta(hours=7))
STATIONS = ("RIS-1", "RIS-2", "RIS-3", "RIS-4", "RIS-5")
ROLE_NAME = {
    Role.CORRIDOR_HEAD: "Trưởng bộ phận quản lý hành lang (demo)",
    Role.DUTY_SAFETY_OFFICER: "Cán bộ an toàn bay trực ban (demo)",
    Role.FLIGHT_TEST_TECHNICIAN: "Kỹ thuật viên bay thử (demo)",
    Role.AUDITOR: "Kiểm toán viên (demo)",
    Role.REGULATOR: "Cơ quan quản lý (demo)",
}


def log(*x):
    print(dt.datetime.now().strftime("%H:%M:%S"), *x, file=sys.stderr, flush=True)


def lonlat(x: float, y: float) -> tuple[float, float]:
    return sim.TO_WGS(x, y)


class World:
    def __init__(self, base: str):
        self.base, self.b1 = base, B1(base)
        self.tag = uuid.uuid4().hex[:4]
        self.fleet = Fleet()
        self.fleet.start()
        self.vehicles: dict[str, Vehicle] = {}
        self.flights: dict[str, str] = {}
        self.agents: dict[str, StationAgent] = {}
        self.st_xy = {k: (p.x, p.y) for k, p in sim.stations_utm().items()}
        self.traffic: dict | None = None
        self.rid_ghost: dict | None = None
        self.work = pathlib.Path(tempfile.mkdtemp(prefix="b1-tut-"))
        self.stop = threading.Event()

    # ---------- tiện ích ----------

    def api(self, method: str, path: str, sub: str, role_label: str, body=None, params=None) -> dict:
        """Gọi B1 và trả bản ghi để video hiện: phương thức, đường dẫn, vai trò, thân yêu cầu, mã trạng thái, phản hồi."""
        r = self.b1.call(method, path, sub, json=body, params=params)
        try:
            resp = r.json()
        except ValueError:
            resp = r.text[:2000]
        return {"method": method, "path": path + (f"?{'&'.join(f'{k}={v}' for k, v in params.items())}" if params else ""),
                "role": role_label, "body": body, "status": r.status_code, "response": resp}

    def tokfile(self, name: str, sub: str) -> str:
        p = ROOT / ".dev" / f"tut-{name}.tok"
        p.write_text(token(sub))
        return str(p)

    # ---------- chuẩn bị ----------

    def setup(self) -> dict:
        b1, tag = self.b1, self.tag
        self.admin = f"tut-admin-{tag}"
        subprocess.run([sys.executable, "-m", "b1.admin", "bootstrap", "--issuer", ISSUER, "--subject", self.admin,
                        "--name", "Quản trị hệ thống (demo)"], check=True, cwd=ROOT, env={**os.environ}, capture_output=True)
        corridor = b1.ok("POST", "/v1/organizations", self.admin, json={"name": "Bộ phận quản lý hành lang bay Tây Ninh (demo)",
                                                                       "kind": "corridor"}).json()["id"]
        self.staff = {}
        for role, name in ROLE_NAME.items():
            sub = f"tut-{role.value}-{tag}"
            uid = b1.ok("POST", "/v1/users", self.admin, json={"issuer": ISSUER, "subject": sub, "display_name": name,
                                                               "org_id": corridor, "roles": [role.value]}).json()["id"]
            self.staff[role] = (sub, uid)
        self.head, head_id = self.staff[Role.CORRIDOR_HEAD]
        self.dso = self.staff[Role.DUTY_SAFETY_OFFICER][0]
        self.tech = self.staff[Role.FLIGHT_TEST_TECHNICIAN][0]
        self.aud = self.staff[Role.AUDITOR][0]
        self.reg = self.staff[Role.REGULATOR][0]
        now = dt.datetime.now(TZ)
        b1.ok("POST", "/v1/duty/shifts", self.head, json={"user_id": head_id, "role": "corridor_head",
                                                          "starts_at": (now - dt.timedelta(minutes=1)).isoformat(),
                                                          "ends_at": (now + dt.timedelta(hours=8)).isoformat()})
        b1.ok("PUT", "/v1/scheduling/params/open_blocks", self.head, json={"value": ["block-1", "block-2", "block-3", "block-4"]})

        # Khách hàng chính: hồ sơ do Trưởng bộ phận lập; phương tiện, người điều khiển, giấy tờ khách tự khai trên cổng (video 1).
        org = b1.ok("POST", "/v1/organizations", self.admin, json={"name": "Công ty Bay Thử Tây Ninh (demo)", "kind": "customer"}).json()["id"]
        self.cust = f"tut-kh-{tag}"
        b1.ok("POST", "/v1/users", self.admin, json={"issuer": ISSUER, "subject": self.cust, "display_name": "Nguyễn Khách Hàng (demo)",
                                                      "org_id": org, "roles": ["customer_operator"]})
        self.cust_id = b1.ok("POST", "/v1/registry/customers", self.head, json={"org_id": org, "name": "Công ty Bay Thử Tây Ninh (demo)",
                                                                                "tier": "B"}).json()["id"]
        # Khách hàng thứ hai, đủ hồ sơ sẵn: dùng cho tranh chấp khung và các chuyến bay kèm.
        self.cust2, self.o2 = self._onboard_full("Hợp tác xã Nông nghiệp Số (demo)", "A")

        # Trạm RIS ảo
        for sid in STATIONS:
            sub = f"tut-{sid.lower()}-{tag}"
            b1.ok("POST", "/v1/users", self.admin, json={"issuer": ISSUER, "subject": sub, "display_name": f"Máy tính trạm {sid}",
                                                          "org_id": corridor, "roles": ["ris_station"]})
            tok = token(sub, mfa=False, station_id=sid)
            ag = StationAgent(sid, self.base, (lambda t=tok: t), str(self.work / f"{sid}.db"), policy_every_s=2.0, status_every_s=1.0)
            self.agents[sid] = ag.start()
        threading.Thread(target=self._sensors, daemon=True).start()

        # Khối 2–4 kích hoạt sẵn; Khối 1 để Trưởng bộ phận làm trên màn hình trong video 2.
        for block in ("block-2", "block-3", "block-4"):
            self._activate(block)
        toks = {"head": self.tokfile("head", self.head), "dso": self.tokfile("dso", self.dso), "aud": self.tokfile("aud", self.aud),
                "reg": self.tokfile("reg", self.reg), "cust": self.tokfile("cust", self.cust), "tech": self.tokfile("tech", self.tech)}
        log("chuẩn bị xong")
        return {"tokens": toks}

    def _onboard_full(self, name: str, tier: str) -> tuple[str, dict]:
        b1 = self.b1
        org = b1.ok("POST", "/v1/organizations", self.admin, json={"name": name, "kind": "customer"}).json()["id"]
        sub = f"tut-kh2-{self.tag}"
        b1.ok("POST", "/v1/users", self.admin, json={"issuer": ISSUER, "subject": sub, "display_name": name, "org_id": org,
                                                      "roles": ["customer_operator"]})
        cid = b1.ok("POST", "/v1/registry/customers", self.head, json={"org_id": org, "name": name, "tier": tier}).json()["id"]
        uas = f"1581F2HTX{self.tag.upper()}0001"
        aid = b1.ok("POST", "/v1/registry/aircraft", sub, json={
            "uas_id": uas, "vn_registration_no": f"VN-UAS-HTX-{self.tag}", "model": "Phun rải 30 kg (demo)", "mtow_kg": 45,
            "max_speed_ms": 15, "in_testing": True, "flight_mgmt_device_id": f"QLHD-HTX-{self.tag}", "config_ref": "fw-2.1/radio-B"}).json()["id"]
        pid = b1.ok("POST", "/v1/registry/pilots", sub, json={"full_name": "Trần Điều Khiển (demo)", "unified_id": "079090000002"}).json()["id"]
        for kind, (otype, oid) in {"registration_certificate": ("aircraft", aid), "technical_status_certificate": ("aircraft", aid),
                                   "pilot_licence": ("pilot", pid), "test_permit": ("customer", cid), "insurance": ("customer", cid)}.items():
            d = b1.ok("POST", "/v1/registry/documents", sub, json={"owner_type": otype, "owner_id": oid, "kind": kind,
                                                                    "number": f"{kind[:3].upper()}-HTX-01", "valid_from": "2026-01-01T00:00:00Z",
                                                                    "valid_to": "2028-12-31T23:59:59Z"}).json()
            b1.ok("POST", f"/v1/registry/documents/{d['id']}/verify", self.head, json={"decision": "verified"})
        b1.ok("POST", f"/v1/registry/aircraft/{aid}/verify-device", self.head)
        for i in range(1, 9):
            b1.ok("POST", f"/v1/registry/aircraft/{aid}/conformance", self.tech, json={"test": f"CT-{i}", "passed": True,
                                                                                       "tested_at": "2026-11-01T00:00:00Z"})
        return sub, {"customer_id": cid, "aircraft_id": aid, "pilot_id": pid, "uas_id": uas}

    def _activate(self, block: str, hours: float = 6) -> str:
        b1 = self.b1
        t0 = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
        act = b1.ok("POST", "/v1/airspace/activations", self.head, json={
            "block_id": block, "starts_at": (t0 - dt.timedelta(minutes=5)).isoformat(),
            "ends_at": (t0 + dt.timedelta(hours=hours)).isoformat()}).json()
        sha = b1.ok("GET", f"/v1/airspace/activations/{act['id']}/package", self.head).headers["X-Package-SHA256"]
        b1.ok("POST", f"/v1/airspace/activations/{act['id']}/coordination", self.head, json={
            "result": "approved", "package_sha256": sha, "reference": f"CV-{block}-DEMO", "counterpart": "Cơ quan điều hành bay (giả lập)"})
        b1.ok("POST", f"/v1/airspace/activations/{act['id']}/activate", self.head)
        return act["id"]

    # ---------- cảm biến trạm: thời tiết, Remote ID của phương tiện, ADS-B khi có tình huống ----------

    def _nearest(self, x: float, y: float) -> str:
        return min(self.st_xy, key=lambda k: math.hypot(self.st_xy[k][0] - x, self.st_xy[k][1] - y))

    def _sensors(self):
        i = 0
        while not self.stop.is_set():
            t = time.time()
            ti = iso(t)
            if i % 20 == 0:
                for sid, ag in self.agents.items():
                    ag.record({"stream": "weather", "time": {"tStation": ti}, "kind": "measured", "windSpeedMs": 4.0 + (i // 20) % 3,
                               "windGustMs": 7.0, "heightAglM": 10})
            for name, v in list(self.vehicles.items()):
                if not v.armed:
                    continue
                lon, lat = lonlat(v.x, v.y)
                self.agents[self._nearest(v.x, v.y)].record({
                    "stream": "rid", "time": {"tSource": ti, "tStation": ti}, "transport": "bt5_long_range", "uasId": v.uas_id,
                    "uasIdType": "serial", "position": {"lat": round(lat, 7), "lon": round(lon, 7)},
                    "altitude": {"value": round(v.alt), "reference": "AGL"}, "signalDbm": -78.0})
            tr = self.traffic
            if tr and t < tr["until"]:
                k = (t - tr["t0"]) * 60.0  # m dọc tuyến của tàu bay có người lái, 60 m/s
                x, y = tr["x0"] + tr["ux"] * k, tr["y0"] + tr["uy"] * k
                lon, lat = lonlat(x, y)
                self.agents[self._nearest(x, y)].record({
                    "stream": "adsb", "time": {"tSource": ti, "tStation": ti}, "icao24": "888A01", "callsign": "VN-B612",
                    "position": {"lat": round(lat, 6), "lon": round(lon, 6)}, "altitude": {"value": 300.0, "reference": "AMSL"},
                    "groundSpeed": 60.0, "track": tr["track"], "signalDbm": -66.0})
            g = self.rid_ghost
            if g and t < g["until"]:
                lon, lat = lonlat(g["x"], g["y"])
                self.agents[self._nearest(g["x"], g["y"])].record({
                    "stream": "rid", "time": {"tSource": ti, "tStation": ti}, "transport": "wifi_nan", "uasId": "UNKNOWN0420XYZ",
                    "uasIdType": "serial", "position": {"lat": round(lat, 7), "lon": round(lon, 7)},
                    "altitude": {"value": 60, "reference": "AGL"}, "signalDbm": -85.0})
            i += 1
            self.stop.wait(0.5)

    # ---------- chuyến bay ----------

    def twin_flight(self, uas: str, customer_id: str, blocks: list[str]) -> str:
        cmd = [sys.executable, "-m", "b1.admin", "twin-flight", "--uas-id", uas, "--customer-id", customer_id,
               "--start-in-min", "2", "--minutes", "150"]
        for b in blocks:
            cmd += ["--block", b]
        out = subprocess.run(cmd, check=True, cwd=ROOT, env={**os.environ, "B1_ALLOW_TWIN_TOOLS": "1"}, capture_output=True, text=True)
        return out.stdout.strip().splitlines()[-1]

    def launch(self, name: str, fid: str, uas: str, cust_sub: str, route, speed: float):
        v = Vehicle(fid, uas, route, speed=speed, alt=100.0, name=name)
        link = HttpsLink(v, self.base, token(cust_sub, scope="telemetry:write"), Jwks(self.base))
        self.fleet.add(v, link)
        self.vehicles[name] = v
        self.flights[name] = fid

    def reroute(self, name: str, route) -> None:
        v = self.vehicles[name]
        with v.lock:
            v.route, v.wp = [(v.x, v.y), *route], 1


# ---------- các thao tác cho kịch bản ----------

def act_setup(w: World, q):
    return w.setup()


def act_verify_docs(w: World, q):
    """Trưởng bộ phận xác nhận giấy tờ khách vừa nộp; kỹ thuật viên ghi CT-1…8 (giao diện cán bộ cho việc này chưa có)."""
    calls = []
    docs = w.b1.ok("GET", "/v1/registry/documents", w.head, params={"customer_id": w.cust_id}).json()["items"]
    calls.append(w.api("GET", "/v1/registry/documents", w.head, "Trưởng bộ phận", params={"customer_id": w.cust_id, "status": "submitted"}))
    for d in docs:
        if d["status"] == "submitted":
            c = w.api("POST", f"/v1/registry/documents/{d['id']}/verify", w.head, "Trưởng bộ phận", body={"decision": "verified"})
            calls.append(c)
    ac = w.b1.ok("GET", "/v1/registry/aircraft", w.head, params={"customer_id": w.cust_id}).json()["items"]
    for a in ac:
        calls.append(w.api("POST", f"/v1/registry/aircraft/{a['id']}/verify-device", w.head, "Trưởng bộ phận"))
        for i in range(1, 9):
            c = w.api("POST", f"/v1/registry/aircraft/{a['id']}/conformance", w.tech, "Kỹ thuật viên bay thử",
                      body={"test": f"CT-{i}", "passed": True, "tested_at": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)).isoformat()})
            if i in (1, 8):
                calls.append(c)
    w.aircraft = ac[0] if ac else None
    return {"calls": calls}


def act_ct_rest(w: World, q):
    """Video 1 quay Kỹ thuật viên ghi CT-1 trên màn hình Hồ sơ; các bài còn lại ghi nhanh ở đây cho đủ 8 bài."""
    ac = w.b1.ok("GET", "/v1/registry/aircraft", w.head, params={"customer_id": w.cust_id}).json()["items"]
    for a in ac:
        for i in range(2, 9):
            w.b1.ok("POST", f"/v1/registry/aircraft/{a['id']}/conformance", w.tech, json={
                "test": f"CT-{i}", "passed": True, "report_ref": f"BB-CT-{i}/2026",
                "tested_at": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=3)).isoformat()})
    w.aircraft = ac[0] if ac else None
    return {"aircraft_id": ac[0]["id"] if ac else None}


def act_competitor(w: World, q):
    """Khách thứ hai (nhóm ưu tiên cao hơn) đặt cùng ngày, cùng khung 1, Khối 1 với khách chính."""
    day = q.get("day")
    r = w.api("POST", "/v1/scheduling/requests", w.cust2, "Khách hàng khác (nhóm ưu tiên 2)", body={
        "aircraft_id": w.o2["aircraft_id"], "pilot_id": w.o2["pilot_id"], "priority_group": 2, "priority_basis": "Công văn thử nghiệm số 12", "bvlos": True,
        "block_ids": ["block-1"], "items": [{"day": day, "slot": 0}]})
    return {"calls": [r]}


def act_schedule_run(w: World, q):
    r = w.api("POST", "/v1/scheduling/runs", w.head, "Trưởng bộ phận")
    out = {"calls": [r]}
    if r["status"] < 300 and isinstance(r["response"], dict):
        dec = r["response"].get("decisions") or []
        r["response"] = {k: v for k, v in r["response"].items() if k != "decisions"}
        r["response"]["decisions"] = dec[:6]
    return out


def act_flights(w: World, q):
    """Tạo chuyến bản sao số: A (khách chính, Khối 1, chưa cho phép), B (Khối 2), C (Khối 3, sẽ bay ra khỏi khối)."""
    a = w.aircraft or w.b1.ok("GET", "/v1/registry/aircraft", w.head, params={"customer_id": w.cust_id}).json()["items"][0]
    w.aircraft = a
    fa = w.twin_flight(a["uas_id"], w.cust_id, ["block-1"])
    w.flights["A"] = fa
    fb = w.twin_flight(w.o2["uas_id"], w.o2["customer_id"], ["block-2"])
    w.b1.ok("POST", f"/v1/flights/{fb}/takeoff-clearance", w.dso, json={**CHECK, "confirm": True})
    route_b = [pt(k) for k in (16, 18, 20, 22, 24, 26, 28, 26, 24, 22, 20, 18, 16)] * 3
    w.launch("B", fb, w.o2["uas_id"], w.cust2, route_b, 14.0)
    ref = w.b1.ok("GET", f"/v1/flights/{fa}", w.aud).json()
    return {"A": fa, "B": fb, "A_ref": ref.get("request_ref")}


def act_clear_bad(w: World, q):
    """Cho phép cất cánh thiếu một mục kiểm tra: B1 từ chối 409 và nói rõ thiếu gì."""
    body = {**CHECK, "emergency_plan": {"ok": False, "note": "chưa có phương án khẩn nguy"}, "confirm": True}
    return {"calls": [w.api("POST", f"/v1/flights/{w.flights['A']}/takeoff-clearance", w.dso, "Cán bộ an toàn bay trực ban", body=body)]}


def act_clear_ok(w: World, q):
    body = {k: {"ok": True, "note": n} for k, n in (("weather", "gió 5 m/s, giật 7 m/s"), ("ris_stations", "5/5 trạm L0"),
                                                       ("network", "cáp quang + 4G dự phòng"), ("conformance_monitoring", "đang chạy"),
                                                       ("emergency_plan", "PA-KN-01"))}
    c = w.api("POST", f"/v1/flights/{w.flights['A']}/takeoff-clearance", w.dso, "Cán bộ an toàn bay trực ban", body={**body, "confirm": True})
    if isinstance(c["response"], dict) and "signature" in c["response"]:
        c["response"]["signature"] = str(c["response"]["signature"])[:60] + "…"
    return {"calls": [c]}


def act_takeoff_a(w: World, q):
    route_a = [pt(k) for k in (2, 4, 6, 8, 10, 12, 13.5, 12, 10, 8, 6, 4, 2)] * 3
    w.launch("A", w.flights["A"], w.aircraft["uas_id"], w.cust, route_a, 14.0)
    return {"ok": True}


def act_traffic(w: World, q):
    """Tàu bay có người lái bay ngang qua gần phương tiện A trong khoảng 70 giây."""
    v = w.vehicles["A"]
    x0, y0 = v.x - 2500.0, v.y - 1200.0
    ux, uy = 2500.0, 1200.0
    n = math.hypot(ux, uy)
    w.traffic = {"t0": time.time(), "until": time.time() + float(q.get("s", 70)), "x0": x0, "y0": y0, "ux": ux / n, "uy": uy / n,
                 "track": round(math.degrees(math.atan2(ux, uy)) % 360, 1)}
    return {"ok": True}


def act_rid_ghost(w: World, q):
    x, y = pt(24.0, 300.0)
    w.rid_ghost = {"x": x, "y": y, "until": time.time() + float(q.get("s", 40))}
    return {"ok": True}


def act_deviate(w: World, q):
    """B lệch khỏi tim tuyến sang phải `off` m (vùng bình thường ±500 m, vùng dự phòng ±750 m)."""
    v = w.vehicles["B"]
    off = float(q.get("off", 650))
    from shapely.geometry import Point
    km = sim.centerline_utm().project(Point(v.x, v.y)) / 1000.0
    w.reroute("B", [pt(km + 0.2, off), pt(km + 1.6, off), pt(km + 2.0, 0), pt(26, 0), pt(28, 0), pt(26, 0), pt(24, 0), pt(22, 0)] * 2)
    return {"km": km}


def act_back(w: World, q):
    from shapely.geometry import Point
    v = w.vehicles["B"]
    km = sim.centerline_utm().project(Point(v.x, v.y)) / 1000.0
    w.reroute("B", [pt(km + 0.3, 0), *[pt(k) for k in (24, 26, 28, 26, 24, 22, 20, 18)] * 3])
    return {"ok": True}


def act_flight_c(w: World, q):
    """Chuyến C ở Khối 3, bay dọc tuyến 18 m/s về phía Khối 4: sắp chạm ranh rồi ra khỏi khối, B1 tự ra lệnh hạ cánh."""
    fc = w.twin_flight(f"SIMC{w.tag.upper()}0003", w.o2["customer_id"], ["block-3"])
    w.b1.ok("POST", f"/v1/flights/{fc}/takeoff-clearance", w.dso, json={**CHECK, "confirm": True})
    w.launch("C", fc, f"SIMC{w.tag.upper()}0003", w.cust2, [pt(k) for k in (41.0, 41.5, 42.0, 42.5, 43.5, 45)], 18.0)
    return {"C": fc}


def act_degrade(w: World, q):
    sid, what = q["station"], q["what"]
    ag = w.agents[sid]
    if what == "cellular":
        ag.set_link("cellular")
    elif what == "fiber":
        ag.set_link("fiber")
    elif what == "ups":
        ag.set_power("ups", float(q.get("min", 20)))
    elif what == "grid":
        ag.set_power("grid")
    elif what == "down":
        ag.set_power("down")
    return {"ok": True}


def act_land(w: World, q):
    """Kết thúc chuyến: người điều khiển cho phương tiện hạ cánh tại điểm cuối (chế độ LAND, 1,5 m/s)."""
    name = q.get("name", "A")
    v = w.vehicles[name]
    with v.lock:
        v.route, v.wp = [(v.x, v.y)], 1
        v.mode = "LAND"
        v.events.append({"event": "mode", "t": time.time(), "mode": "LAND", "command_id": None})
    return {"ok": True}


def act_tokens(w: World, q):
    """Ghi lại token mới (đăng nhập lại): ký báo cáo, ký sự cố cần đăng nhập trong 10 phút gần nhất."""
    return {"tokens": {"head": w.tokfile("head", w.head), "dso": w.tokfile("dso", w.dso), "aud": w.tokfile("aud", w.aud),
                       "reg": w.tokfile("reg", w.reg), "cust": w.tokfile("cust", w.cust), "tech": w.tokfile("tech", w.tech)}}


def act_state(w: World, q):
    out = {}
    for name, fid in w.flights.items():
        f = w.b1.ok("GET", f"/v1/flights/{fid}", w.aud).json()
        out[name] = {"id": fid, "state": f["state"], "ref": f.get("request_ref")}
    return out


def act_records(w: World, q):
    fid = w.flights[q.get("name", "A")]
    recs = w.b1.call("GET", f"/v1/flights/{fid}/records", w.aud)
    reps = w.b1.call("GET", f"/v1/flights/{fid}/reports", w.aud)
    return {"records": recs.json() if recs.status_code == 200 else recs.status_code,
            "reports": reps.json() if reps.status_code == 200 else reps.status_code}


ACTIONS = {k[4:]: v for k, v in globals().items() if k.startswith("act_")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8011")
    ap.add_argument("--port", type=int, default=9100)
    a = ap.parse_args()
    w = World(a.base)

    class H(BaseHTTPRequestHandler):
        def log_message(self, *x):
            pass

        def do_GET(self):  # noqa: N802
            u = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            name = u.path.strip("/")
            try:
                res, code = ACTIONS[name](w, q), 200
                log("thao tác", name, "xong")
            except Exception as e:  # noqa: BLE001
                res, code = {"error": str(e), "trace": traceback.format_exc()[-2000:]}, 500
                log("thao tác", name, "lỗi", e)
            data = json.dumps(res, ensure_ascii=False, default=str).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", a.port), H)
    log("máy chủ điều khiển kịch bản ở", a.port)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
