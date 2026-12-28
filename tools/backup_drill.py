"""Diễn tập khôi phục B1 có đo giờ (Đặc tả Mục 8.2): mất cả máy chủ CSDL lẫn kho cục bộ, khôi phục từ kho ngoài nơi đặt.

Kịch bản (bản sao số, đồng hồ thật):

1. Dựng CSDL vận hành như khi triển khai (postgis/postgis:17-3.5, `deploy/backup/`: lưu trữ WAL vào kho cục bộ), B1 chạy
   trên đó, bản sao đầy đủ, rồi có tải: chuyến A bay rồi hạ cánh (B1 tự lập gói hồ sơ), chuyến B bay liên tục gửi telemetry
   2 Hz; bản sao gia tăng; việc `files` chạy định kỳ (`--push-every`, thay cho cron 5 phút) đẩy kho cục bộ ra ngoài nơi đặt.
2. Sự cố: giết B1, xoá container và dữ liệu CSDL, xoá kho cục bộ và thư mục gói hồ sơ (mất cả nơi đặt hệ thống).
3. Khôi phục, tính giờ từ lúc công bố sự cố: lấy kho cục bộ từ kho ngoài nơi đặt (restic), ghép chuỗi bản sao
   (pg_combinebackup), phát lại WAL tới đoạn cuối có ở kho ngoài nơi đặt, dựng CSDL mới, trả gói hồ sơ, chạy B1.
4. Kiểm: B1 trả lời; chuỗi nhật ký kiểm toán nguyên vẹn; mọi gói hồ sơ kiểm được niêm phong; số bản ghi từng bảng so với lúc
   sự cố; dữ liệu mất tính bằng giờ của mẫu telemetry cuối có trước sự cố và sau khôi phục.

Đạt khi: khôi phục ≤4 giờ (phần mềm quản lý bay), mất dữ liệu ≤15 phút (CSDL vận hành, hồ sơ chuyến bay), nhật ký và gói hồ
sơ nguyên vẹn.

Cần: docker, restic, kho restic ngoài nơi đặt (`B1_RESTIC_REPO`, `RESTIC_PASSWORD_FILE`, `AWS_*`, tuỳ chọn `B1_RESTIC_ARGS`),
JWKS phát triển như các công cụ nghiệm thu khác (B1_JWKS_FILE, B1_OIDC_ISSUER).

    python tools/backup_drill.py --work /tmp/drill --load-s 240 --push-every 60
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import shutil
import subprocess
import sys
import threading
import time

import httpx
import sqlalchemy as sa

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from b1.identity.roles import Role  # noqa: E402
from tools.at_step3_twin import B1, onboard  # noqa: E402
from tools.at_step4_twin import CHECK, simple_sample, token, ts  # noqa: E402
from tools.at_step7_twin import Server, wait  # noqa: E402
from tools.dev_token import ISSUER  # noqa: E402

IMAGE = "postgis/postgis:17-3.5"
BK = ROOT / "deploy" / "backup"
PG_UID = "999"


def log(*x):
    print(dt.datetime.now().strftime("%H:%M:%S"), *x, file=sys.stderr, flush=True)


def sh(cmd: list[str], check: bool = True, env: dict | None = None, **kw) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True, env=env, **kw)
    if check and r.returncode:
        raise RuntimeError(f"{' '.join(cmd)[:200]}: {(r.stderr or r.stdout)[-800:]}")
    return r


def own(path: pathlib.Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    sh(["chown", "-R", f"{PG_UID}:{PG_UID}", str(path)])


def start_db(name: str, port: int, data: str, backup: pathlib.Path, extra: list[str] | None = None) -> None:
    """`data`: tên volume docker hoặc thư mục; `backup`: kho cục bộ gắn vào /backup."""
    sh(["docker", "rm", "-f", name], check=False)
    sh(["docker", "run", "-d", "--name", name, "-p", f"127.0.0.1:{port}:5432",
        "-e", "POSTGRES_USER=b1", "-e", "POSTGRES_PASSWORD=b1", "-e", "POSTGRES_DB=b1",
        "-v", f"{data}:/var/lib/postgresql/data", "-v", f"{backup}:/backup",
        "-v", f"{BK / 'postgresql-backup.conf'}:/etc/postgresql/postgresql-backup.conf:ro",
        "-v", f"{BK / 'b1-archive-wal'}:/usr/local/bin/b1-archive-wal:ro",
        "-v", f"{BK / '50-backup.sh'}:/docker-entrypoint-initdb.d/50-backup.sh:ro", *(extra or []), IMAGE])


def db_ready(url: str) -> bool:
    try:
        e = sa.create_engine(url)
        with e.connect() as c:
            ok = c.execute(sa.text("SELECT NOT pg_is_in_recovery() AND current_setting('archive_mode') = 'on'")).scalar()
        e.dispose()
        return bool(ok)
    except Exception:  # noqa: BLE001
        return False


def table_counts(eng) -> dict[str, int]:
    with eng.connect() as c:
        tabs = c.execute(sa.text("SELECT schemaname || '.' || tablename FROM pg_tables WHERE schemaname NOT IN "
                                 "('pg_catalog', 'information_schema', 'public', 'tiger', 'topology') ORDER BY 1")).scalars().all()
        return {t: c.execute(sa.text(f"SELECT count(*) FROM {t}")).scalar() for t in tabs}


class Flight(threading.Thread):
    """Gửi telemetry 2 Hz quanh km 3 (Khối 1); `land_after_s` thì hạ cánh (tắt động cơ 12 giây)."""

    def __init__(self, base: str, fid: str, uas: str, tok: str, land_after_s: float | None = None):
        super().__init__(daemon=True)
        self.base, self.fid, self.uas, self.tok, self.land = base, fid, uas, tok, land_after_s
        self.stop, self.sent, self.failed = threading.Event(), 0, 0

    def run(self):
        c = httpx.Client(base_url=self.base, timeout=3, headers={"Authorization": f"Bearer {self.tok}"})
        t0, n = time.time(), 0
        while not self.stop.is_set():
            el = time.time() - t0
            if self.land and el > self.land + 14:
                return
            s = simple_sample(self.fid, self.uas, time.time(), [], 2.5 + (n % 100) * 0.01)
            if self.land and el > self.land:
                s.update(armed=False, altitude={"value": 0.0, "reference": "AGL"},
                         velocity={"groundSpeed": 0.0, "verticalSpeed": 0.0, "track": 318.0})
            try:
                r = c.post(f"/telemetry/v1/flights/{self.fid}/samples", json={"samples": [s]})
                self.sent += r.status_code == 202
            except httpx.HTTPError:
                self.failed += 1
            n += 1
            self.stop.wait(0.5)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", default="/tmp/b1-drill")
    ap.add_argument("--port", type=int, default=8019)
    ap.add_argument("--db-port", type=int, default=55432)
    ap.add_argument("--load-s", type=float, default=240, help="giây có tải sau bản sao đầy đủ, trước sự cố")
    ap.add_argument("--push-every", type=float, default=60, help="chu kỳ việc files (triển khai thật: 5 phút)")
    ap.add_argument("--out", default="docs/acceptance/step7-backup")
    a = ap.parse_args()
    work = pathlib.Path(a.work)
    if work.exists():
        shutil.rmtree(work)
    local, records, status_file = work / "backup-local", work / "records", work / "backup-status.json"
    own(local)
    records.mkdir(parents=True)
    url = f"postgresql+psycopg://b1:b1@127.0.0.1:{a.db_port}/b1"
    benv = {**os.environ, "B1_BACKUP_STATUS_FILE": str(status_file), "B1_BACKUP_DIR": str(local), "B1_BACKUP_DIR_DB": "/backup",
            "B1_PG_EXEC": "docker exec -u postgres b1-drill-db", "B1_RECORDS_DIR": str(records)}
    tool = [sys.executable, str(BK / "b1_backup.py")]
    res: dict = {"started_at": dt.datetime.now(dt.timezone.utc).isoformat(), "image": IMAGE, "push_every_s": a.push_every,
                 "offsite": os.environ.get("B1_RESTIC_REPO", "").split("@")[-1]}
    timeline: list[dict] = []

    def mark(what: str, **kw):
        timeline.append({"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "event": what, **kw})
        log(what, kw or "")

    # 1. Dựng hệ thống và tải
    sh(["docker", "volume", "rm", "-f", "b1-drill-data"], check=False)
    start_db("b1-drill-db", a.db_port, "b1-drill-data", local)
    assert wait(lambda: db_ready(url), 90), "CSDL không chạy lên"
    sh(tool + ["init"], env=benv)
    os.environ.update(B1_DATABASE_URL=url, B1_RECORDS_DIR=str(records), B1_RECORDS_SETTLE_S="5",
                      B1_BACKUP_STATUS_FILE=str(status_file), B1_BACKUP_CHECK_EVERY_S="5")
    logdir = work / "logs"
    logdir.mkdir()
    srv = Server(a.port, logdir)
    srv.start()
    b1 = B1(srv.base)
    tag = os.urandom(3).hex()
    admin = f"drill-admin-{tag}"
    sh([sys.executable, "-m", "b1.admin", "bootstrap", "--issuer", ISSUER, "--subject", admin, "--name", "Quản trị diễn tập"], cwd=ROOT)
    corridor = b1.ok("POST", "/v1/organizations", admin, json={"name": f"Hành lang diễn tập {tag}", "kind": "corridor"}).json()["id"]
    staff = {}
    for role in (Role.CORRIDOR_HEAD, Role.DUTY_SAFETY_OFFICER, Role.FLIGHT_TEST_TECHNICIAN, Role.AUDITOR, Role.IT_ENGINEER):
        sub = f"drill-{role.value}-{tag}"
        b1.ok("POST", "/v1/users", admin, json={"issuer": ISSUER, "subject": sub, "display_name": role.value, "org_id": corridor,
                                                 "roles": [role.value]})
        staff[role] = sub
    head, dso, tech, aud, it = (staff[r] for r in (Role.CORRIDOR_HEAD, Role.DUTY_SAFETY_OFFICER, Role.FLIGHT_TEST_TECHNICIAN,
                                                   Role.AUDITOR, Role.IT_ENGINEER))
    o = onboard(b1, admin, head, tech, tag)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    act = b1.ok("POST", "/v1/airspace/activations", head, json={"block_id": "block-1", "starts_at": (now - dt.timedelta(minutes=5)).isoformat(),
                                                                "ends_at": (now + dt.timedelta(hours=3)).isoformat()}).json()
    sha = b1.ok("GET", f"/v1/airspace/activations/{act['id']}/package", head).headers["X-Package-SHA256"]
    b1.ok("POST", f"/v1/airspace/activations/{act['id']}/coordination", head, json={
        "result": "approved", "package_sha256": sha, "reference": f"CV-DRILL-{tag}", "counterpart": "Bản sao số"})
    b1.ok("POST", f"/v1/airspace/activations/{act['id']}/activate", head)

    def twin_flight(uas: str) -> str:
        out = sh([sys.executable, "-m", "b1.admin", "twin-flight", "--uas-id", uas, "--customer-id", o["customer_id"], "--block", "block-1",
                  "--start-in-min", "2", "--minutes", "120"], cwd=ROOT, env={**os.environ, "B1_ALLOW_TWIN_TOOLS": "1"})
        fid = out.stdout.strip().splitlines()[-1]
        b1.ok("POST", f"/v1/flights/{fid}/takeoff-clearance", dso, json={**CHECK, "confirm": True})
        return fid

    mark("hệ thống chạy, đã có dữ liệu ban đầu")
    r = sh(tool + ["db", "--type", "full"], env=benv)
    mark("bản sao đầy đủ", label=json.loads(status_file.read_text())["repos"]["local"]["db"]["label"])
    tel_tok = token(o["customer"], scope="telemetry:write")
    fa = twin_flight(o["uas_id"])
    flight_a = Flight(srv.base, fa, o["uas_id"], tel_tok, land_after_s=40)
    flight_a.start()
    uas_b = f"SIM0002DR{tag.upper()}"
    b1.ok("POST", "/v1/registry/aircraft", o["customer"], json={
        "uas_id": uas_b, "vn_registration_no": f"VN-DR-{tag}", "model": "mô phỏng", "mtow_kg": 25, "max_speed_ms": 30, "in_testing": True,
        "flight_mgmt_device_id": f"QLHD-DR-{tag}", "config_ref": "fw-1.0"})
    fb = twin_flight(uas_b)
    flight_b = Flight(srv.base, fb, uas_b, tel_tok)
    flight_b.start()

    stop_push = threading.Event()
    pushes: list[dict] = []

    def pusher():
        while not stop_push.wait(a.push_every):
            r = sh(tool + ["files"], check=False, env=benv)
            pushes.append({"at": time.time(), "ok": r.returncode == 0})

    th_push = threading.Thread(target=pusher, daemon=True)
    th_push.start()
    t_load = time.time()
    rec_a = wait(lambda: b1.ok("GET", f"/v1/flights/{fa}/records", aud).json()["items"], 120, 1.0)
    mark("chuyến A hạ cánh, B1 đã lập gói hồ sơ", wait_s=rec_a)
    time.sleep(max(0, a.load_s / 2 - (time.time() - t_load)))
    sh(tool + ["db", "--type", "incr"], env=benv)
    mark("bản sao gia tăng", label=json.loads(status_file.read_text())["repos"]["local"]["db"]["label"])
    time.sleep(max(0, a.load_s - (time.time() - t_load)))
    bk = b1.ok("GET", "/v1/data/backup", it).json()
    res["b1_backup_status_before"] = {"ok": bk["ok"], "problems": bk["problems"], "wal_age_s": bk["wal"]["age_s"],
                                      "archived_count": bk["wal"]["archived_count"],
                                      "offsite_wal_age_s": bk["repos"].get("offsite", {}).get("wal", {}).get("age_s")}
    records_before = b1.ok("GET", "/v1/records", aud).json()["items"]

    # 2. Sự cố
    eng = sa.create_engine(url)
    with eng.connect() as c:
        last_prod = c.execute(sa.text("SELECT max(t_source) FROM telemetry.sample WHERE flight_id = :f"), {"f": fb}).scalar()
    counts_before = table_counts(eng)
    eng.dispose()
    last_push = max((p["at"] for p in pushes if p["ok"]), default=None)
    flight_b.stop.set()
    stop_push.set()
    srv.kill()
    sh(["docker", "rm", "-f", "b1-drill-db"])
    sh(["docker", "volume", "rm", "-f", "b1-drill-data"])
    shutil.rmtree(local)
    shutil.rmtree(records)
    t0 = time.time()
    mark("SỰ CỐ: mất máy chủ CSDL, kho cục bộ, kho gói hồ sơ; bắt đầu khôi phục",
         last_offsite_push_s_before=round(t0 - last_push, 1) if last_push else None)

    # 3. Khôi phục từ kho ngoài nơi đặt
    steps = {}
    restore = work / "restore"
    s0 = time.time()
    sh(["restic", "-r", os.environ["B1_RESTIC_REPO"], *os.environ.get("B1_RESTIC_ARGS", "").split(), "restore", f"latest:{local}",
        "--target", str(restore)])
    steps["lấy kho cục bộ từ kho ngoài nơi đặt (restic)"] = round(time.time() - s0, 1)
    res["restored_bytes"] = sum(f.stat().st_size for f in restore.rglob("*") if f.is_file())
    meta = sorted((json.loads(p.read_text()) for p in (restore / "base").glob("*/b1-backup.json")), key=lambda m: m["label"])
    full_i = max(i for i, m in enumerate(meta) if m["type"] == "full")
    chain = [m["label"] for m in meta[full_i:]]
    s0 = time.time()
    newdata, local2, records2 = work / "data2", work / "backup-local2", work / "records2"
    own(local2)
    (local2 / "wal").mkdir()
    (local2 / "base").mkdir()
    own(local2)
    sh(["chown", "-R", f"{PG_UID}:{PG_UID}", str(restore)])
    newdata.mkdir()
    own(newdata)
    sh(["docker", "run", "--rm", "-u", PG_UID, "-v", f"{restore}:/r:ro", "-v", f"{newdata}:/out", IMAGE, "pg_combinebackup",
        *[f"/r/base/{x}" for x in chain], "-o", "/out/data"])
    pgdata = newdata / "data"
    (pgdata / "recovery.signal").write_text("")
    with open(pgdata / "postgresql.auto.conf", "a", encoding="utf-8") as f:
        f.write("\n# diễn tập khôi phục: phát lại WAL lấy từ kho ngoài nơi đặt\nrestore_command = 'cp /restore/wal/%f %p'\n"
                "recovery_target_timeline = 'latest'\n")
    sh(["chown", "-R", f"{PG_UID}:{PG_UID}", str(pgdata)])
    sh(["chmod", "700", str(pgdata)])
    steps["ghép chuỗi bản sao (pg_combinebackup)"] = round(time.time() - s0, 1)
    s0 = time.time()
    start_db("b1-drill-db2", a.db_port, str(pgdata), local2, ["-v", f"{restore}:/restore:ro"])
    ok = wait(lambda: db_ready(url), 600, 0.5)
    steps["phát lại WAL, CSDL mới nhận kết nối"] = round(time.time() - s0, 1)
    if not ok:
        res["error"] = sh(["docker", "logs", "--tail", "40", "b1-drill-db2"], check=False).stderr[-2000:]
    s0 = time.time()
    shutil.copytree(restore / "records", records2)
    steps["trả kho gói hồ sơ"] = round(time.time() - s0, 1)
    s0 = time.time()
    os.environ.update(B1_RECORDS_DIR=str(records2))
    srv.start()
    steps["chạy B1"] = round(time.time() - s0, 1)
    rto = round(time.time() - t0, 1)
    mark("B1 chạy lại trên dữ liệu khôi phục", rto_s=rto)

    # 4. Kiểm
    eng = sa.create_engine(url)
    with eng.connect() as c:
        last_rest = c.execute(sa.text("SELECT max(t_source) FROM telemetry.sample WHERE flight_id = :f"), {"f": fb}).scalar()
        tl = c.execute(sa.text("SELECT timeline_id FROM pg_control_checkpoint()")).scalar()
    counts_after = table_counts(eng)
    eng.dispose()
    loss = round((last_prod - last_rest).total_seconds(), 1) if last_prod and last_rest else None
    audit = sh([sys.executable, "-m", "b1.admin", "verify-audit"], check=False, cwd=ROOT)
    recs = b1.ok("GET", "/v1/records", aud).json()["items"]
    verified = {r["id"]: b1.call("GET", f"/v1/records/{r['id']}/verify", aud).json() for r in recs}
    rec_ok = bool(recs) and all(v.get("ok") for v in verified.values())
    api_ok = b1.call("GET", f"/v1/flights/{fa}", aud).status_code == 200 and b1.call("GET", "/v1/airspace/activations", head).status_code == 200
    diff = {t: {"before": counts_before.get(t), "after": counts_after.get(t)} for t in sorted(set(counts_before) | set(counts_after))
            if counts_before.get(t) != counts_after.get(t)}
    srv.stop()
    sh(["docker", "rm", "-f", "b1-drill-db2"], check=False)
    res.update({
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(), "timeline": timeline, "restored_from": "offsite",
        "restore_chain": chain, "restore_steps_s": steps, "rto_s": rto, "rto_limit_s": 4 * 3600,
        "data_loss_s": loss, "data_loss_limit_s": 15 * 60, "last_sample_before": last_prod and last_prod.isoformat(),
        "last_sample_restored": last_rest and last_rest.isoformat(), "new_timeline": tl,
        "audit_chain": audit.stdout.strip()[-300:], "audit_ok": audit.returncode == 0,
        "records": {"before": len(records_before), "restored": len(recs), "seal_ok": rec_ok,
                    "verify": {k: {x: v.get(x) for x in ("ok", "sha256_ok", "signature_ok") if x in v} for k, v in verified.items()}},
        "api_ok": api_ok, "tables": len(counts_after), "tables_changed": diff,
        "flights": {"A_landed_with_record": fa, "B_streaming": fb, "B_samples_sent": flight_b.sent},
        "restore_mb_per_s": round(res["restored_bytes"] / 1e6 / steps["lấy kho cục bộ từ kho ngoài nơi đặt (restic)"], 1)
        if steps["lấy kho cục bộ từ kho ngoài nơi đặt (restic)"] else None,
        "data_loss_bound_s": "archive_timeout (300 s) + chu kỳ đẩy ra ngoài nơi đặt",
        "offsite_pushes": len(pushes), "offsite_push_failures": sum(1 for p in pushes if not p["ok"]),
    })
    res["pass"] = bool(ok and rto <= 4 * 3600 and loss is not None and loss <= 15 * 60 and res["audit_ok"] and rec_ok and api_ok
                       and len(recs) == len(records_before))
    out = ROOT / a.out
    out.with_suffix(".json").write_text(json.dumps(res, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    sh(tool + ["drill", "--report", str(out.with_suffix(".json"))], env=benv, check=False)
    print(json.dumps({k: res[k] for k in ("pass", "rto_s", "data_loss_s", "audit_ok", "api_ok")} | {"records": res["records"]["seal_ok"]},
                     ensure_ascii=False))
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
