#!/usr/bin/env python3
"""Sao lưu B1 theo quy tắc 3-2-1 và ghi tệp tình trạng cho B1 theo dõi (Đặc tả Mục 8.2).

Ba bản, hai loại phương tiện, một bản ngoài nơi đặt hệ thống:
  1. Bản đang chạy: CSDL vận hành, thư mục kho gói hồ sơ.
  2. Kho cục bộ `B1_BACKUP_DIR`: đĩa hoặc NAS riêng (khác thiết bị), mã hoá mức đĩa. PostgreSQL đẩy WAL vào đây liên tục
     (archive_command, archive_timeout 5 phút); bản sao đầy đủ (Chủ nhật) và gia tăng (hằng ngày) bằng pg_basebackup của
     PostgreSQL 17; bản chép kho gói hồ sơ (gói ghi một lần nên chỉ chép tệp mới).
  3. Kho ngoài nơi đặt: kho đối tượng S3 ở nơi khác, restic (mã hoá AES-256, khử trùng lặp) chụp toàn bộ kho cục bộ mỗi 5 phút.

    b1_backup.py init                       # một lần: tạo kho restic ngoài nơi đặt
    b1_backup.py db --type full|incr        # bản sao CSDL vào kho cục bộ, rồi đẩy ra ngoài nơi đặt
    b1_backup.py files                      # chép gói hồ sơ mới vào kho cục bộ, đẩy kho cục bộ (kèm WAL) ra ngoài nơi đặt
    b1_backup.py verify                     # pg_verifybackup bản đầy đủ mới nhất; restic check
    b1_backup.py prune                      # giữ 2 chuỗi bản sao ở kho cục bộ, 35 ngày ở kho ngoài nơi đặt
    b1_backup.py drill --report tệp.json    # ghi kết quả diễn tập khôi phục (tools/backup_drill.py) vào tệp tình trạng

Biến môi trường:
    B1_BACKUP_STATUS_FILE   tệp tình trạng (mặc định /var/lib/b1/backup-status.json); B1 đọc cùng tệp (backup_status_file)
    B1_BACKUP_DIR           kho cục bộ nhìn từ máy chạy công cụ này
    B1_BACKUP_DIR_DB        cùng kho đó nhìn từ máy CSDL (mặc định /backup)
    B1_PG_EXEC              tiền tố chạy công cụ PostgreSQL trên máy CSDL bằng người dùng postgres
                            (ví dụ "docker exec -u postgres b1-db"); B1_PG_USER (mặc định b1)
    B1_RECORDS_DIR          thư mục kho gói hồ sơ (records_dir của B1)
    B1_RESTIC_REPO          kho restic ngoài nơi đặt (ví dụ s3:https://…/b1); RESTIC_PASSWORD_FILE, AWS_ACCESS_KEY_ID,
                            AWS_SECRET_ACCESS_KEY; B1_RESTIC_ARGS tham số thêm (chỉ ở bản sao số, ví dụ "--insecure-tls").
                            Để trống: chế độ chỉ kho cục bộ (tạm, khi chưa có kho ngoài): bỏ các bước restic
    B1_KEEP_FULLS           số chuỗi bản sao giữ ở kho cục bộ (mặc định 2); WAL cũ hơn chuỗi giữ lại bị dọn
Mã thoát khác 0 khi có bước lỗi; lỗi được ghi vào tệp tình trạng để B1 cảnh báo.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def env(name: str, default: str | None = None) -> str:
    v = os.environ.get(name, default)
    if v is None:
        raise SystemExit(f"thiếu biến môi trường {name}")
    return v


def status_path() -> pathlib.Path:
    return pathlib.Path(env("B1_BACKUP_STATUS_FILE", "/var/lib/b1/backup-status.json"))


@contextlib.contextmanager
def status():
    """Đọc, sửa, ghi tệp tình trạng dưới khoá (cron có thể chạy chồng hai việc)."""
    p = status_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p.with_suffix(".lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            st = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        except ValueError:
            st = {}
        yield st
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)


def note(repo: str, kind: str, ok: bool, **info) -> None:
    with status() as st:
        r = st.setdefault("repos", {}).setdefault(repo, {}).setdefault(kind, {})
        if ok:
            r.update(last_ok=now(), **info)
        else:
            r["last_error"] = {"at": now(), **info}


def run(cmd: list[str], check: bool = False) -> subprocess.CompletedProcess:
    print("+", " ".join(shlex.quote(c) for c in cmd), file=sys.stderr, flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode:
        raise RuntimeError((r.stderr or r.stdout).strip()[-500:])
    return r


def pg(*args: str) -> list[str]:
    return shlex.split(os.environ.get("B1_PG_EXEC", "")) + list(args)


def restic(*args: str) -> list[str]:
    return ["restic", "-r", env("B1_RESTIC_REPO"), *shlex.split(os.environ.get("B1_RESTIC_ARGS", "")), *args]


def offsite_enabled() -> bool:
    return bool(os.environ.get("B1_RESTIC_REPO"))


def local_dir() -> pathlib.Path:
    return pathlib.Path(env("B1_BACKUP_DIR"))


def db_dir() -> str:
    return os.environ.get("B1_BACKUP_DIR_DB", "/backup")


def bases() -> list[dict]:
    """Các bản sao CSDL ở kho cục bộ theo thời gian: tên, loại, bản gốc (với gia tăng)."""
    out = []
    root = local_dir() / "base"
    for d in sorted(root.iterdir()) if root.exists() else []:
        meta = d / "b1-backup.json"
        if d.is_dir() and meta.exists():
            out.append(json.loads(meta.read_text(encoding="utf-8")))
    return out


def chain(items: list[dict] | None = None) -> list[dict]:
    """Chuỗi để khôi phục: bản đầy đủ mới nhất và các bản gia tăng sau nó."""
    items = bases() if items is None else items
    fulls = [i for i, b in enumerate(items) if b["type"] == "full"]
    return items[fulls[-1]:] if fulls else []


def start_wal(label: str) -> str | None:
    txt = (local_dir() / "base" / label / "backup_label").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"START WAL LOCATION: \S+ \(file ([0-9A-F]{24})\)", txt)
    return m.group(1) if m else None


# ---------- việc ----------

def push_offsite(what: str) -> bool:
    """Chụp toàn bộ kho cục bộ (bản sao CSDL, WAL, gói hồ sơ) vào kho ngoài nơi đặt."""
    if not offsite_enabled():
        return True  # chế độ chỉ kho cục bộ: tệp tình trạng không có mục offsite, B1 vẫn cảnh báo thiếu bản ngoài nơi đặt
    r = run(restic("backup", str(local_dir()), "--tag", "b1", "--json", "--quiet"))
    if r.returncode:
        for kind in ("db", "wal", "files"):
            note("offsite", kind, False, message=(r.stderr or r.stdout)[-500:], during=what)
        return False
    snap = {}
    for line in r.stdout.splitlines():
        with contextlib.suppress(ValueError):
            d = json.loads(line)
            if d.get("message_type") == "summary":
                snap = {"snapshot": d.get("snapshot_id"), "bytes_added": d.get("data_added")}
    wal = sorted(p.name for p in (local_dir() / "wal").glob("[0-9A-F]" * 24))
    c = chain()
    note("offsite", "wal", True, last_wal=wal[-1] if wal else None, **snap)
    if c:
        note("offsite", "db", True, label=c[-1]["label"], type=c[-1]["type"], **snap)
    if (local_dir() / "records").exists():
        note("offsite", "files", True, **snap)
    return True


def cmd_init(a) -> int:
    if offsite_enabled():
        r = run(restic("init"))
        if r.returncode and "already" not in (r.stderr + r.stdout):
            sys.stderr.write(r.stderr)
            return 1
    (local_dir() / "base").mkdir(parents=True, exist_ok=True)
    (local_dir() / "records").mkdir(parents=True, exist_ok=True)
    return 0


def cmd_db(a) -> int:
    label = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ") + f"-{a.type}"
    c = chain()
    if a.type == "incr" and not c:
        print("chưa có bản đầy đủ: làm bản đầy đủ", file=sys.stderr)
        a.type, label = "full", label.replace("-incr", "-full")
    target = f"{db_dir()}/base/{label}"
    cmd = pg("pg_basebackup", "-U", os.environ.get("B1_PG_USER", "b1"), "-D", target, "-Fp", "-X", "stream", "--checkpoint=fast",
             "--label", f"b1 {label}")
    if a.type == "incr":
        cmd += ["--incremental", f"{db_dir()}/base/{c[-1]['label']}/backup_manifest"]
    r = run(cmd)
    if r.returncode:
        note("local", "db", False, message=(r.stderr or r.stdout)[-500:], type=a.type)
        return 1
    meta = {"label": label, "type": a.type, "parent": c[-1]["label"] if a.type == "incr" else None, "at": now()}
    if a.type == "full":
        v = run(pg("pg_verifybackup", "-n", target))  # WAL đi kèm đã nằm trong bản sao (-X stream)
        meta["verified"] = v.returncode == 0
        if v.returncode:
            note("local", "db", False, message=f"pg_verifybackup: {(v.stderr or v.stdout)[-400:]}", type=a.type)
            return 1
    (local_dir() / "base" / label / "b1-backup.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    note("local", "db", True, label=label, type=a.type)
    return 0 if push_offsite("db") else 1


def cmd_files(a) -> int:
    src = pathlib.Path(env("B1_RECORDS_DIR"))
    dst = local_dir() / "records"
    rc = 0
    try:
        n = 0
        for f in src.rglob("*"):
            if not f.is_file():
                continue
            t = dst / f.relative_to(src)
            if t.exists() and t.stat().st_size == f.stat().st_size:
                continue  # gói ghi một lần: đã chép thì thôi
            t.parent.mkdir(parents=True, exist_ok=True)
            tmp = t.with_name("." + t.name + ".tmp")
            shutil.copy2(f, tmp)
            os.replace(tmp, t)
            n += 1
        note("local", "files", True, copied=n, total=sum(1 for x in dst.rglob("*") if x.is_file()))
    except OSError as e:
        note("local", "files", False, message=str(e)[:500])
        rc = 1
    return rc | (0 if push_offsite("files") else 1)


def cmd_verify(a) -> int:
    c = chain()
    rc = 0
    if c:
        v = run(pg("pg_verifybackup", "-n", f"{db_dir()}/base/{c[0]['label']}"))
        rc |= v.returncode != 0
        sys.stderr.write(v.stdout + v.stderr)
    if offsite_enabled():
        r = run(restic("check"))
        rc |= r.returncode != 0
    with status() as st:
        st["verify"] = {"at": now(), "ok": rc == 0, "full": c[0]["label"] if c else None}
    return int(rc)


def cmd_prune(a) -> int:
    items = bases()
    fulls = [i for i, b in enumerate(items) if b["type"] == "full"]
    keep = max(1, int(os.environ.get("B1_KEEP_FULLS", "2")))
    if len(fulls) > keep:
        keep_from = fulls[-keep]
        for b in items[:keep_from]:
            shutil.rmtree(local_dir() / "base" / b["label"])
        oldest = start_wal(items[keep_from]["label"])
        if oldest:
            run(pg("pg_archivecleanup", f"{db_dir()}/wal", oldest))
    if not offsite_enabled():
        return 0
    r = run(restic("forget", "--tag", "b1", "--keep-within", "35d", "--prune"))
    return int(r.returncode != 0)


def cmd_drill(a) -> int:
    rep = json.loads(pathlib.Path(a.report).read_text(encoding="utf-8"))
    with status() as st:
        st["drill"] = {"at": rep.get("finished_at"), "ok": rep.get("pass"), "rto_s": rep.get("rto_s"),
                       "data_loss_s": rep.get("data_loss_s"), "restored_from": rep.get("restored_from"), "report": a.report}
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    d = sub.add_parser("db")
    d.add_argument("--type", choices=("full", "incr"), default="incr")
    sub.add_parser("files")
    sub.add_parser("verify")
    sub.add_parser("prune")
    r = sub.add_parser("drill")
    r.add_argument("--report", required=True)
    a = ap.parse_args()
    return {"init": cmd_init, "db": cmd_db, "files": cmd_files, "verify": cmd_verify, "prune": cmd_prune, "drill": cmd_drill}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
