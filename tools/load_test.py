"""Thử tải: bao nhiêu phương tiện bay cùng lúc gửi telemetry 5 Hz thì B1 còn giữ được độ trễ cảnh báo.

Tăng dần số chuyến đang bay (mỗi chuyến một mẫu mỗi 200 ms qua HTTPS I-07). Một chuyến dò cứ 15 giây vượt trần 3 giây; một
cán bộ mở luồng bản đồ trực tiếp. Mỗi bậc đo: độ trễ cảnh báo (giờ nguồn của mẫu vượt trần → lúc luồng nhận cảnh báo),
thời gian trả lời POST, mẫu gửi trễ so với lịch phía khách, tỉ lệ mẫu được nhận, tần số ảnh chụp bản đồ, CPU của tiến trình B1. Dừng khi cảnh báo p95 vượt 2 s (ngưỡng bước 4)
hoặc quá 1% mẫu không được nhận. Mặc định gửi theo lô 1 giây như I-07 quy định cho HTTPS.

    B1_JWKS_FILE=.dev/jwks.json B1_OIDC_ISSUER=https://idp.b1.local/realms/b1 \\
      uvicorn --factory b1.app:create_app --port 8011           # CSDL mới, một tiến trình như ảnh Docker
    python tools/load_test.py --base http://localhost:8011 --steps 10,20,40,80 --step-seconds 90 --pid <pid uvicorn>
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import os
import pathlib
import statistics
import subprocess
import sys
import threading
import time
import uuid

import httpx

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from b1.identity.roles import Role  # noqa: E402
from tools.at_step3_twin import B1, onboard  # noqa: E402
from tools.at_step4_twin import CHECK, LiveListener, pct, simple_sample, token, ts  # noqa: E402
from tools.dev_token import ISSUER  # noqa: E402


def cpu_seconds(pid: int | None) -> float | None:
    if not pid:
        return None
    f = pathlib.Path(f"/proc/{pid}/stat").read_text().split()
    return (int(f[13]) + int(f[14])) / os.sysconf("SC_CLK_TCK")


async def fly(base: str, tok: str, fid: str, uas: str, stop: float, km0: float, probe: bool, stats: dict, batch: int) -> None:
    """Một phương tiện 5 Hz. HTTPS gửi theo lô `batch` mẫu (I-07: lô ≤ 1 giây); batch=1 là mỗi mẫu một yêu cầu."""
    async with httpx.AsyncClient(base_url=base, timeout=10, headers={"Authorization": f"Bearer {tok}"}) as c:
        n, t0, buf = 0, time.time(), []
        while True:
            t = t0 + n * 0.2
            if t >= stop:
                return
            if t > time.time():
                await asyncio.sleep(t - time.time())
            s = simple_sample(fid, uas, t, [], km0 + n * 0.0005)
            if probe and (t - t0) % 15 < 3:
                s["altitude"]["value"] = 400.0   # vượt trần → cảnh báo CEILING
            buf.append(s)
            n += 1
            if len(buf) < batch:
                continue
            t1 = time.perf_counter()
            try:
                r = await c.post(f"/telemetry/v1/flights/{fid}/samples", json={"samples": buf})
                got = r.json().get("accepted", 0) if r.status_code == 202 else 0
            except httpx.HTTPError:
                got = 0
            stats["rtt"].append((time.perf_counter() - t1) * 1000)
            stats["ok"] += got
            stats["err"] += len(buf) - got
            stats["lag"].append(time.time() - t)   # mẫu cuối lô gửi trễ bao nhiêu so với lịch
            buf = []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8011")
    ap.add_argument("--steps", default="10,20,40,80")
    ap.add_argument("--step-seconds", type=float, default=90)
    ap.add_argument("--batch", type=int, default=5, help="số mẫu mỗi yêu cầu HTTPS (5 = lô 1 giây ở 5 Hz)")
    ap.add_argument("--limit-ms", type=float, default=2000, help="ngưỡng độ trễ cảnh báo p95 (bước 4: 2 giây)")
    ap.add_argument("--pid", type=int, help="pid tiến trình B1 để đo CPU")
    ap.add_argument("--out", default="docs/acceptance/load-test.json")
    a = ap.parse_args()
    steps = [int(x) for x in a.steps.split(",")]
    tag = uuid.uuid4().hex[:6]
    b1 = B1(a.base)

    admin = f"lt-admin-{tag}"
    subprocess.run([sys.executable, "-m", "b1.admin", "bootstrap", "--issuer", ISSUER, "--subject", admin, "--name", "Thử tải"],
                   check=True, cwd=ROOT, capture_output=True)
    corridor = b1.ok("POST", "/v1/organizations", admin, json={"name": f"Hành lang thử tải {tag}", "kind": "corridor"}).json()["id"]
    staff = {}
    for role in (Role.CORRIDOR_HEAD, Role.DUTY_SAFETY_OFFICER, Role.FLIGHT_TEST_TECHNICIAN):
        sub = f"lt-{role.value}-{tag}"
        b1.ok("POST", "/v1/users", admin, json={"issuer": ISSUER, "subject": sub, "display_name": role.value, "org_id": corridor,
                                                 "roles": [role.value]})
        staff[role] = sub
    head, dso, tech = staff[Role.CORRIDOR_HEAD], staff[Role.DUTY_SAFETY_OFFICER], staff[Role.FLIGHT_TEST_TECHNICIAN]
    o = onboard(b1, admin, head, tech, tag)
    cust_tok = token(o["customer"], scope="telemetry:write")
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    for blk in ("block-1", "block-2", "block-3"):
        act = b1.ok("POST", "/v1/airspace/activations", head, json={"block_id": blk, "starts_at": (now - dt.timedelta(minutes=5)).isoformat(),
                                                                    "ends_at": (now + dt.timedelta(hours=4)).isoformat()}).json()
        sha = b1.ok("GET", f"/v1/airspace/activations/{act['id']}/package", head).headers["X-Package-SHA256"]
        b1.ok("POST", f"/v1/airspace/activations/{act['id']}/coordination", head, json={
            "result": "approved", "package_sha256": sha, "reference": f"CV-LT-{tag}", "counterpart": "Thử tải"})
        b1.ok("POST", f"/v1/airspace/activations/{act['id']}/activate", head)

    flights: list[tuple[str, str]] = []

    def add_flight(i: int) -> None:
        uas = f"SIMLT{tag.upper()}{i:04d}"
        out = subprocess.run([sys.executable, "-m", "b1.admin", "twin-flight", "--uas-id", uas, "--customer-id", o["customer_id"],
                              "--block", "block-1", "--block", "block-2", "--block", "block-3", "--start-in-min", "1",
                              "--minutes", "150"], check=True, cwd=ROOT, env={**os.environ, "B1_ALLOW_TWIN_TOOLS": "1"},
                             capture_output=True, text=True)
        fid = out.stdout.strip().splitlines()[-1]
        b1.ok("POST", f"/v1/flights/{fid}/takeoff-clearance", dso, json={**CHECK, "confirm": True})
        flights.append((fid, uas))

    print(f"tạo {max(steps)} chuyến…", flush=True)
    for i in range(max(steps)):
        add_flight(i)
    time.sleep(65)  # chuyến bắt đầu sau 1 phút
    lis = LiveListener(a.base, dso)
    lis.start()
    assert lis.ready.wait(10)
    probe_fid = flights[0][0]
    results = []
    for n in steps:
        stats = {"rtt": [], "ok": 0, "err": 0, "lag": []}
        t_start = time.time()
        n_alerts0, n_snaps0 = len(lis.alerts), len(lis.snaps)
        cpu0 = cpu_seconds(a.pid)
        stop = t_start + a.step_seconds

        async def run():
            await asyncio.gather(*(fly(a.base, cust_tok, fid, uas, stop, 3.0 + (i % 40) * 1.0, i == 0, stats, a.batch)
                                   for i, (fid, uas) in enumerate(flights[:n])))
        asyncio.run(run())
        time.sleep(2)
        cpu1 = cpu_seconds(a.pid)
        lat = []
        for t, e in lis.alerts[n_alerts0:]:
            al = e.get("alert", {})
            if e.get("kind") == "alert.raised" and al.get("flight_id") == probe_fid and al.get("kind") == "CEILING" and al.get("t_source"):
                lat.append((t - ts(al["t_source"])) * 1000)
        snaps = lis.snaps[n_snaps0:]
        sent = stats["ok"] + stats["err"]
        r = {"uav": n, "seconds": a.step_seconds, "batch": a.batch, "samples_per_s": round(sent / a.step_seconds, 1),
             "client_lag_p95_s": round(pct(stats["lag"], 95), 2) if stats["lag"] else None,
             "accepted_pct": round(100 * stats["ok"] / sent, 2) if sent else None,
             "post_p50_ms": round(statistics.median(stats["rtt"]), 1) if stats["rtt"] else None,
             "post_p95_ms": pct(stats["rtt"], 95), "alert_n": len(lat), "alert_p50_ms": round(statistics.median(lat), 1) if lat else None,
             "alert_p95_ms": pct(lat, 95), "alert_max_ms": round(max(lat), 1) if lat else None,
             "live_snapshots_hz": round(len(snaps) / a.step_seconds, 2),
             "b1_cpu_pct": round(100 * (cpu1 - cpu0) / a.step_seconds, 1) if cpu0 is not None else None}
        results.append(r)
        print(json.dumps(r, ensure_ascii=False), flush=True)
        if (r["alert_p95_ms"] or 1e9) > a.limit_ms or (r["accepted_pct"] or 0) < 99:
            break
    out = ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"date": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "cpus": os.cpu_count(),
                               "steps": results}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
