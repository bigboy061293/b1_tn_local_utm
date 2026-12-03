"""AT-05 trên bản sao số: Network Remote ID toàn tuyến qua USS của B1 (ASTM F3411-22a).

Đặc tả B1 v0.1, AT-05: "Network Remote ID ≥1 Hz trên 100% chiều dài; tỷ lệ đối chiếu ghi vào báo cáo". Khác lần thử khái
niệm ở bước 1 (`poc/netrid_full_route.py`, bên cung cấp là mock_uss), lần này bên cung cấp là **B1**:

1. Chuẩn bị qua API của B1: nhà khai thác hồ sơ đầy đủ, cả 4 khối đã hiệp đồng và kích hoạt, một chuyến của bản sao số dùng
   cả 4 khối, cho phép cất cánh (B1 phải gửi được ý định bay F3548 lên DSS thì mới cho phép, điều kiện USS_INTENT).
2. Phương tiện của bản sao số (`twin.sim.Aircraft`) bay hết tim tuyến, gửi telemetry I-07 qua HTTPS theo đồng hồ thật
   (mặc định 5 Hz). B1 tự đăng ký ISA từng khối lên DSS và trả Remote ID từ telemetry đó.
3. Một bên hiển thị độc lập (mock_uss `riddp` của InterUSS) bám theo phương tiện mỗi giây với khung nhìn 0,9 × 0,9 km, đi qua
   DSS để tìm ISA của B1 và hỏi B1 như một màn hình giám sát của USS khác.

Đo được:
- tỷ lệ số giây bên hiển thị thấy chuyến trên toàn tuyến (chỉ tiêu 100%), các đoạn Km hở;
- tốc độ Remote ID bên hiển thị nhận được (số vị trí mới mỗi giây, chỉ tiêu ≥1 Hz) và độ trễ dữ liệu;
- tỷ lệ đối chiếu: số giây vị trí hiển thị khớp telemetry đã gửi trong `rid_mismatch_m` (100 m) và định danh hiển thị (UAS ID)
  khớp phương tiện đã đăng ký, trên số giây thấy chuyến.

Chạy khi hệ sinh thái InterUSS cục bộ đang chạy và B1 chạy trong mạng thử (`B1_ONLY=1 tools/uss_qualifier/run.sh`):
    B1_DATABASE_URL=postgresql+psycopg://b1:b1@localhost:5432/b1_ussq \\
      python tools/at05_netrid_twin.py --base http://<IP của container b1-uss> --riddp http://localhost:8083
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import pathlib
import queue
import subprocess
import sys
import threading
import time
import urllib.parse
import uuid

import httpx

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from b1.identity.roles import Role  # noqa: E402
from tools.at_step3_twin import B1, onboard  # noqa: E402
from tools.at_step4_twin import token  # noqa: E402
from tools.dev_token import ISSUER  # noqa: E402
from twin import sim  # noqa: E402

CHECK = {k: {"ok": True} for k in ("weather", "ris_stations", "network", "conformance_monitoring", "emergency_plan")}
VIEW_HALF_M = 450.0      # khung nhìn 0,9 km: F3411 chỉ trả từng chuyến khi đường chéo ≤2 km
MISMATCH_M = 100.0       # như B1_RID_MISMATCH_M (đối chiếu Remote ID với telemetry)
BLOCKS = ("block-1", "block-2", "block-3", "block-4")


def iso(t: float) -> str:
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def eco_token(oauth: str, scope: str, aud: str) -> str:
    q = urllib.parse.urlencode({"intended_audience": aud, "scope": scope, "sub": "b1_at05"})
    return httpx.get(f"{oauth}?{q}", timeout=10).json()["access_token"]


def pct(xs: list[float], p: float) -> float | None:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, max(0, math.ceil(p / 100 * len(xs)) - 1))] if xs else None


def log(*x):
    print(dt.datetime.now().strftime("%H:%M:%S"), *x, flush=True)


def prepare(b1: B1, tag: str) -> dict:
    admin = f"at05-admin-{tag}"
    subprocess.run([sys.executable, "-m", "b1.admin", "bootstrap", "--issuer", ISSUER, "--subject", admin, "--name", "Quản trị AT-05"],
                   check=True, cwd=ROOT, env={**os.environ}, capture_output=True)
    corridor = b1.ok("POST", "/v1/organizations", admin, json={"name": f"Hành lang AT-05 {tag}", "kind": "corridor"}).json()["id"]
    staff = {}
    for role in (Role.CORRIDOR_HEAD, Role.DUTY_SAFETY_OFFICER, Role.FLIGHT_TEST_TECHNICIAN):
        sub = f"at05-{role.value}-{tag}"
        b1.ok("POST", "/v1/users", admin, json={"issuer": ISSUER, "subject": sub, "display_name": role.value, "org_id": corridor,
                                                 "roles": [role.value]})
        staff[role] = sub
    head, dso, tech = (staff[r] for r in (Role.CORRIDOR_HEAD, Role.DUTY_SAFETY_OFFICER, Role.FLIGHT_TEST_TECHNICIAN))
    o = onboard(b1, admin, head, tech, tag)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    active = {x["block_id"] for x in b1.ok("GET", "/v1/airspace/activations", head).json()["items"]
              if x["state"] == "active" and dt.datetime.fromisoformat(x["ends_at"]) > now + dt.timedelta(hours=2)}
    for bid in BLOCKS:
        if bid in active:
            continue
        act = b1.ok("POST", "/v1/airspace/activations", head, json={"block_id": bid, "starts_at": (now - dt.timedelta(minutes=5)).isoformat(),
                                                                    "ends_at": (now + dt.timedelta(hours=3)).isoformat()}).json()
        sha = b1.ok("GET", f"/v1/airspace/activations/{act['id']}/package", head).headers["X-Package-SHA256"]
        b1.ok("POST", f"/v1/airspace/activations/{act['id']}/coordination", head, json={
            "result": "approved", "package_sha256": sha, "reference": f"CV-AT05-{tag}-{bid}", "counterpart": "Bản sao số (giả lập I-05)"})
        b1.ok("POST", f"/v1/airspace/activations/{act['id']}/activate", head)
    args = [sys.executable, "-m", "b1.admin", "twin-flight", "--uas-id", o["uas_id"], "--customer-id", o["customer_id"],
            "--start-in-min", "1", "--minutes", "90"]
    for bid in BLOCKS:
        args += ["--block", bid]
    out = subprocess.run(args, check=True, cwd=ROOT, env={**os.environ, "B1_ALLOW_TWIN_TOOLS": "1"}, capture_output=True, text=True)
    fid = out.stdout.strip().splitlines()[-1]
    # Cho phép cất cánh cần ý định bay đã được DSS nhận (vòng đồng bộ USS mỗi 5 giây)
    end = time.time() + 90
    while True:
        r = b1.call("POST", f"/v1/flights/{fid}/takeoff-clearance", dso, json={**CHECK, "confirm": True})
        if r.status_code < 300:
            break
        if time.time() > end:
            raise RuntimeError(f"không cho phép cất cánh được: {r.status_code} {r.text[:400]}")
        time.sleep(3)
    return {**o, "flight_id": fid, "head": head, "dso": dso}


class Sender(threading.Thread):
    """Gửi telemetry I-07 theo hàng đợi, ghi lại điểm đã gửi (thời điểm, x, y theo UTM)."""

    def __init__(self, base: str, fid: str, tok: str):
        super().__init__(daemon=True)
        self.c = httpx.Client(base_url=base, timeout=10, headers={"Authorization": f"Bearer {tok}"})
        self.fid, self.q = fid, queue.Queue()
        self.stats = {"sent": 0, "accepted": 0, "failed": 0}

    def run(self):
        while (s := self.q.get()) is not None:
            try:
                r = self.c.post(f"/telemetry/v1/flights/{self.fid}/samples", json={"samples": [s]})
                self.stats["sent"] += 1
                if r.status_code == 202:
                    self.stats["accepted"] += r.json()["accepted"]
                else:
                    self.stats["failed"] += 1
            except httpx.HTTPError:
                self.stats["failed"] += 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True, help="API của B1 (container b1-uss)")
    ap.add_argument("--riddp", default="http://localhost:8083", help="mock_uss riddp (bên hiển thị độc lập)")
    ap.add_argument("--oauth", default="http://localhost:8085/token")
    ap.add_argument("--dss", default="http://localhost:8001", help="DSS (kiểm ISA của B1 sau khi hạ cánh)")
    ap.add_argument("--speed", type=float, default=30.0, help="m/s; 30 m/s bay hết tuyến trong ~30 phút")
    ap.add_argument("--alt", type=float, default=120.0, help="m AGL")
    ap.add_argument("--hz", type=float, default=5.0, help="tần số telemetry I-07")
    ap.add_argument("--max-km", type=float, default=None, help="chỉ bay tới Km này (chạy thử ngắn)")
    ap.add_argument("--out", default="docs/acceptance/step8-at05.json")
    a = ap.parse_args()
    tag = uuid.uuid4().hex[:6]
    b1 = B1(a.base)
    log("chuẩn bị chuyến bay qua API của B1")
    o = prepare(b1, tag)
    cust_tok = token(o["customer"], scope="telemetry:write")
    fid, uas = o["flight_id"], o["uas_id"]
    log(f"chuyến {fid}, UAS {uas}, đã cho phép cất cánh")

    line = sim.centerline_utm()
    length = line.length if a.max_km is None else min(line.length, a.max_km * 1000)
    ac = sim.Aircraft(line, 0.0, a.speed, a.alt, uas)
    duration = math.ceil(length / a.speed)
    sender = Sender(a.base, fid, cust_tok)
    sender.start()
    sent: list[tuple[float, float, float]] = []    # (t, x, y)
    sent_lock = threading.Lock()
    t0 = time.time() + 10.0    # cất cánh 10 giây sau khi được phép (B1 đồng bộ ISA mỗi 5 giây)
    stop = threading.Event()

    def fly():
        k = 0
        while not stop.is_set():
            t = t0 + k / a.hz
            if t > t0 + duration + 15:     # 15 giây trên mặt đất sau khi tới cuối tuyến (disarmed)
                break
            wait = t - time.time()
            if wait > 0:
                time.sleep(wait)
            el = t - t0
            s = ac.state(min(el, duration), [])
            lon, lat = sim.TO_WGS(s["x"], s["y"])
            armed = el <= duration
            sender.q.put({"flightId": fid, "uasId": uas, "timeSource": iso(t), "position": {"lat": round(lat, 7), "lon": round(lon, 7)},
                          "altitude": {"value": a.alt if armed else 0.0, "reference": "AGL"},
                          "velocity": {"groundSpeed": s["speed"] if armed else 0.0, "verticalSpeed": 0.0, "track": round(s["track"], 1)},
                          "gnss": {"fixType": "3d", "satellites": 16, "hdop": 0.6}, "energy": {"batteryPercent": 80.0, "voltage": 47.0},
                          "flightMode": {"mode": "AUTO", "autonomy": "automatic"}, "armed": armed, "safetyFlags": [],
                          "c2Link": {"state": "ok"}})
            with sent_lock:
                sent.append((t, s["x"], s["y"]))
            k += 1
        sender.q.put(None)

    flyer = threading.Thread(target=fly, daemon=True)
    flyer.start()
    log(f"bay {length / 1000:.2f} km trong {duration} s, telemetry {a.hz:g} Hz")

    dp = httpx.Client(base_url=a.riddp, timeout=10)
    aud = urllib.parse.urlparse(a.riddp).hostname
    tok = {"t": "", "exp": 0.0}

    def dp_get(path: str) -> httpx.Response:
        if tok["exp"] < time.time():
            tok["t"], tok["exp"] = eco_token(a.oauth, "dss.read.identification_service_areas", aud), time.time() + 240
        return dp.get(path, headers={"Authorization": f"Bearer {tok['t']}"})

    samples, details_checks = [], []
    last_pos = None
    k = 1    # bên hiển thị bắt đầu hỏi 1 giây sau mẫu telemetry đầu tiên
    try:
        while True:
            target = t0 + k
            wait = target - time.time()
            if wait > 0:
                time.sleep(wait)
            if time.time() > t0 + duration:
                break
            el = time.time() - t0
            s = ac.state(max(el, 0.0), [])
            x, y = s["x"], s["y"]
            lo, hi = sim.TO_WGS(x - VIEW_HALF_M, y - VIEW_HALF_M), sim.TO_WGS(x + VIEW_HALF_M, y + VIEW_HALF_M)
            view = f"{lo[1]:.7f},{lo[0]:.7f},{hi[1]:.7f},{hi[0]:.7f}"
            q0 = time.perf_counter()
            asked = time.time()
            try:
                r = dp_get(f"/riddp/observation/display_data?view={view}")
                code, data = r.status_code, (r.json() if r.status_code == 200 else {})
            except httpx.HTTPError as e:
                code, data = 0, {"error": str(e)}
            q_ms = (time.perf_counter() - q0) * 1000
            rec = {"k": k, "km": round(s["km"], 3), "http": code, "seen": False, "query_ms": round(q_ms, 1)}
            for f in data.get("flights", []):
                p = f.get("most_recent_position") or {}
                if "lat" not in p:
                    continue
                px, py = sim.TO_UTM(p["lng"], p["lat"])
                with sent_lock:
                    cand = [z for z in sent if asked - 60 <= z[0] <= asked]
                if not cand:
                    continue
                best = min(cand, key=lambda z: math.hypot(px - z[1], py - z[2]))
                err = math.hypot(px - best[1], py - best[2])
                new = last_pos is None or (round(p["lat"], 7), round(p["lng"], 7)) != last_pos
                last_pos = (round(p["lat"], 7), round(p["lng"], 7))
                rec.update(seen=True, rid_id=f.get("id"), pos_err_m=round(err, 2), data_age_s=round(time.time() - best[0], 3),
                           age_at_request_s=round(asked - best[0], 3), new_position=new)
                if k % 30 == 0 and f.get("id"):
                    try:
                        d = dp_get(f"/riddp/observation/display_data/{f['id']}")
                        uas_seen = d.json().get("uas", {}).get("id") if d.status_code == 200 else None
                    except (httpx.HTTPError, ValueError):
                        uas_seen = None
                    details_checks.append({"k": k, "uas_id": uas_seen, "ok": uas_seen == uas})
                break
            samples.append(rec)
            if k % 60 == 0:
                log(f"Km {s['km']:6.2f}: {'thấy' if rec['seen'] else 'KHÔNG thấy'} (HTTP {code}, {q_ms:.0f} ms)")
            k = max(k + 1, math.ceil(time.time() - t0))
    except BaseException:
        stop.set()
        raise

    # Hạ cánh (15 giây tắt động cơ), rồi kiểm ISA của B1 được xoá khỏi DSS sau khi điểm cuối cũ hơn 60 giây (NET0610)
    flyer.join(timeout=60)
    end_xy = ac.state(duration, [])
    lo, hi = sim.TO_WGS(end_xy["x"] - 500, end_xy["y"] - 500), sim.TO_WGS(end_xy["x"] + 500, end_xy["y"] + 500)
    area = f"{lo[1]:.6f},{lo[0]:.6f},{lo[1]:.6f},{hi[0]:.6f},{hi[1]:.6f},{hi[0]:.6f},{hi[1]:.6f},{lo[0]:.6f}"
    dss_tok = eco_token(a.oauth, "rid.display_provider", urllib.parse.urlparse(a.dss).hostname)

    def b1_isas() -> int | None:
        try:
            r = httpx.get(f"{a.dss}/rid/v2/dss/identification_service_areas", params={"area": area},
                          headers={"Authorization": f"Bearer {dss_tok}"}, timeout=10)
            return sum(1 for x in r.json().get("service_areas", []) if "/rid/v2" in x.get("uss_base_url", "")
                       and x.get("owner") == "uss_b1") if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return None
    landed_at = time.time()
    isa_after_landing = b1_isas()
    isa_gone_after_s = None
    while time.time() < landed_at + 150:
        time.sleep(5)
        if b1_isas() == 0:
            isa_gone_after_s = round(time.time() - landed_at, 1)
            break
    log(f"ISA của B1 ở cuối tuyến: {isa_after_landing} lúc hạ cánh, xoá sau {isa_gone_after_s} s")

    # Tổng hợp
    n = len(samples)
    seen = [s for s in samples if s["seen"]]
    id_ok_share = (sum(c["ok"] for c in details_checks) / len(details_checks)) if details_checks else 0.0
    matched = [s for s in seen if s["pos_err_m"] <= MISMATCH_M]
    gaps, cur = [], None
    for s in samples:
        if not s["seen"]:
            cur = cur or [s["km"], s["km"]]
            cur[1] = s["km"]
        elif cur:
            gaps.append(cur)
            cur = None
    if cur:
        gaps.append(cur)
    # Tốc độ: số giây có vị trí mới trên số giây thấy chuyến (cửa sổ 1 giây của bên hiển thị)
    new_share = (sum(1 for s in seen if s.get("new_position")) / len(seen)) if seen else 0.0
    summary = {
        "run_at": iso(time.time()), "route_km": round(length / 1000, 2), "speed_ms": a.speed, "telemetry_hz": a.hz,
        "flight_id": fid, "uas_id": uas, "flight_seconds": duration, "sampled_seconds": n, "seen_seconds": len(seen),
        "coverage_percent": round(100 * len(seen) / n, 2) if n else 0.0, "gaps_km": gaps,
        "new_position_share_percent": round(100 * new_share, 2),
        "data_age_s_p50": pct([s["data_age_s"] for s in seen], 50), "data_age_s_p95": pct([s["data_age_s"] for s in seen], 95),
        "data_age_s_max": max((s["data_age_s"] for s in seen), default=None),
        "pos_err_m_p95": pct([s["pos_err_m"] for s in seen], 95),
        "reconciliation": {"position_matched_seconds": len(matched), "position_rate_percent":
                           round(100 * len(matched) / len(seen), 2) if seen else 0.0,
                           "identity_checks": len(details_checks), "identity_rate_percent": round(100 * id_ok_share, 2),
                           "rate_percent": round(100 * len(matched) / len(seen) * id_ok_share, 2) if seen else 0.0,
                           "threshold_m": MISMATCH_M},
        "query_ms_p95": pct([s["query_ms"] for s in samples], 95), "telemetry": sender.stats,
        "isa": {"b1_isas_at_route_end_when_landed": isa_after_landing, "deleted_after_s": isa_gone_after_s},
    }
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"summary": summary, "identity_checks": details_checks, "samples": samples}, ensure_ascii=False, indent=1)
                   + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0 if summary["coverage_percent"] == 100.0 and summary["reconciliation"]["rate_percent"] == 100.0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
