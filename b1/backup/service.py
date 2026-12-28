"""Theo dõi sao lưu (Đặc tả Mục 8.2): B1 cảnh báo khi bản sao lưu cũ quá ngưỡng mất dữ liệu.

Sao lưu do `deploy/backup/` làm: PostgreSQL đẩy WAL liên tục vào kho cục bộ (đĩa hoặc NAS khác thiết bị), pg_basebackup làm
bản sao đầy đủ và gia tăng vào đó, gói hồ sơ được chép vào đó, rồi restic chụp kho cục bộ ra kho ngoài nơi đặt hệ thống mỗi
5 phút. B1 không chạy sao lưu; B1 đọc tình trạng và cảnh báo:

- **WAL:** `pg_stat_archiver` của chính CSDL: lần lưu WAL thành công cuối, số lần lỗi. Quá `backup_wal_max_age_s` (mặc định
  15 phút, ngưỡng mất dữ liệu tối đa của CSDL vận hành) mà không có WAL mới, hoặc lần lỗi mới hơn lần thành công, thì cảnh báo.
- **Bản sao CSDL, kho gói hồ sơ, WAL ở kho ngoài nơi đặt:** tệp tình trạng JSON do `deploy/backup/b1_backup.py` ghi sau mỗi
  lần chạy (`backup_status_file`). Bản sao CSDL cũ quá `backup_base_max_age_s` (mặc định 26 giờ: gia tăng hằng ngày), gói hồ
  sơ hoặc WAL ở kho ngoài nơi đặt cũ quá `backup_files_max_age_s` (15 phút), hoặc lần chạy cuối của một việc lỗi, thì cảnh
  báo. Mỗi kho (cục bộ, ngoài nơi đặt) xét riêng: thiếu bản ngoài nơi đặt là không còn đủ quy tắc 3-2-1.

Cảnh báo `BACKUP` (chủ thể `wal`, `db:<kho>`, `files:<kho>`, `wal:offsite`) đi qua bộ cảnh báo chung; tự đóng khi tình trạng trở lại bình thường.
Không cấu hình `backup_status_file` (máy phát triển) thì chỉ xét WAL, và chỉ khi CSDL bật lưu trữ WAL.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import pathlib
import time

from sqlalchemy import text

from b1.monitoring.rules import Condition

log = logging.getLogger(__name__)

REPOS = ("local", "offsite")
SUBJECTS = ["wal", "status", "verify", "db:local", "files:local", "db:offsite", "files:offsite", "wal:offsite"]


def _ts(s) -> dt.datetime | None:
    if not s:
        return None
    if isinstance(s, dt.datetime):
        return s if s.tzinfo else s.replace(tzinfo=dt.timezone.utc)
    return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def _dur(s: float) -> str:
    return f"{s / 60:.0f} phút" if s < 3 * 3600 else f"{s / 3600:.1f} giờ"


def _age(t: dt.datetime | None, now: dt.datetime) -> float | None:
    return None if t is None else round((now - t).total_seconds(), 1)


class BackupMonitor:
    def __init__(self, settings, *, engine, monitor):
        self.s, self.engine, self.monitor = settings, engine, monitor
        self._last_tick = 0.0

    # ---------- đọc tình trạng ----------

    def wal(self) -> dict:
        with self.engine.connect() as c:
            mode = c.execute(text("SELECT current_setting('archive_mode')")).scalar()
            timeout = c.execute(text("SELECT current_setting('archive_timeout')")).scalar()
            r = c.execute(text("SELECT archived_count, last_archived_wal, last_archived_time, failed_count, last_failed_wal, "
                               "last_failed_time FROM pg_stat_archiver")).mappings().one()
        return {"archive_mode": mode, "archive_timeout": timeout, **{k: r[k] for k in r.keys()}}

    def files(self) -> dict | None:
        if not self.s.backup_status_file:
            return None
        p = pathlib.Path(self.s.backup_status_file)
        if not p.exists():
            return {}
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            return {"error": f"không đọc được tệp tình trạng: {e}"}

    def state(self) -> dict:
        now = dt.datetime.now(dt.timezone.utc)
        w = self.wal()
        problems = []
        wal_on = w["archive_mode"] in ("on", "always")
        last_ok, last_fail = _ts(w["last_archived_time"]), _ts(w["last_failed_time"])
        wal = {"enabled": wal_on, "archive_timeout": w["archive_timeout"], "archived_count": w["archived_count"],
               "last_archived_wal": w["last_archived_wal"], "last_archived_at": last_ok and last_ok.isoformat(),
               "age_s": _age(last_ok, now), "failed_count": w["failed_count"], "last_failed_at": last_fail and last_fail.isoformat(),
               "max_age_s": self.s.backup_wal_max_age_s}
        if wal_on:
            if last_ok is None or wal["age_s"] > self.s.backup_wal_max_age_s:
                problems.append(("wal", f"Chưa lưu được WAL nào trong {self.s.backup_wal_max_age_s / 60:.0f} phút" if last_ok is None else
                                 f"WAL lưu lần cuối cách đây {wal['age_s'] / 60:.0f} phút, quá ngưỡng {self.s.backup_wal_max_age_s / 60:.0f} phút"))
            elif last_fail is not None and last_fail > last_ok:
                problems.append(("wal", f"Lưu WAL {w['last_failed_wal']} lỗi lúc {last_fail:%H:%M:%S} UTC"))
        st = self.files()
        repos = {}
        if st is not None:
            if "error" in st:
                problems.append(("status", st["error"]))
            for repo in REPOS:
                r = (st.get("repos") or {}).get(repo) or {}
                name = "kho cục bộ" if repo == "local" else "kho ngoài nơi đặt hệ thống"
                kinds = [("db", self.s.backup_base_max_age_s, "Bản sao CSDL"), ("files", self.s.backup_files_max_age_s, "Bản sao kho gói hồ sơ")]
                if repo == "offsite":  # WAL ở kho cục bộ đã xét qua pg_stat_archiver
                    kinds.append(("wal", self.s.backup_files_max_age_s, "WAL"))
                repos[repo] = {}
                for kind, lim, what in kinds:
                    x = r.get(kind) or {}
                    t, last_err = _ts(x.get("last_ok")), x.get("last_error")
                    repos[repo][kind] = {**x, "age_s": _age(t, now), "max_age_s": lim}
                    if t is None:
                        problems.append((f"{kind}:{repo}", f"{what} ở {name}: chưa có"))
                    elif (now - t).total_seconds() > lim:
                        problems.append((f"{kind}:{repo}", f"{what} ở {name} cách đây {_dur((now - t).total_seconds())}, "
                                                           f"quá ngưỡng {_dur(lim)}"))
                    elif last_err and _ts(last_err.get("at")) and _ts(last_err["at"]) > t:
                        problems.append((f"{kind}:{repo}", f"{what} ở {name}: lần chạy cuối lỗi: {str(last_err.get('message'))[:200]}"))
            v = st.get("verify") or {}
            if v and not v.get("ok", True):
                problems.append(("verify", f"Kiểm bản sao lúc {v.get('at')} lỗi (bản đầy đủ {v.get('full')})"))
        return {"checked_at": now.isoformat(), "wal": wal, "status_file": self.s.backup_status_file, "repos": repos,
                "drill": (st or {}).get("drill"), "ok": not problems,
                "problems": [{"subject": s, "message": m} for s, m in problems]}

    # ---------- kiểm định kỳ ----------

    def tick(self) -> None:
        now_m = time.monotonic()
        if now_m - self._last_tick < self.s.backup_check_every_s:
            return
        self._last_tick = now_m
        try:
            st = self.state()
        except Exception:  # noqa: BLE001
            log.exception("kiểm sao lưu lỗi")
            return
        bad = {p["subject"]: p["message"] for p in st["problems"]}
        for subject, msg in bad.items():
            self.monitor.raise_condition(Condition("BACKUP", "warning", f"Sao lưu: {msg}", subject=subject,
                                                   data={"subject": subject}), None)
        for subject in SUBJECTS:
            if subject not in bad and self.monitor.is_open(None, "BACKUP", subject):
                self.monitor.resolve_condition(None, "BACKUP", subject)
