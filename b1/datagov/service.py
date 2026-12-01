"""Quản lý dữ liệu (F-11, Mục 7.2): danh mục 3 nhóm, thời hạn lưu, làm mờ, trích xuất có kiểm soát quyền.

- Thời hạn lưu theo nhóm (`retention_days_personal|technical|security`); để trống là chưa chốt (UBND tỉnh quyết), B1 không xoá
  gì của nhóm đó. Nhật ký kiểm toán không bao giờ xoá trước 5 năm (F-12) và chỉ ghi thêm; B1 chưa xoá nhật ký.
- Hết hạn: telemetry chỉ xoá khi chuyến đã có gói hồ sơ kiểm được mã băm (bằng chứng còn nguyên trong gói); bản ghi trạm,
  sự kiện luồng, cảnh báo đã giải toả xoá theo hạn. Gói hồ sơ và báo cáo kết quả bay thử là bằng chứng: không tự xoá, chỉ báo
  số đến hạn để người có thẩm quyền quyết.
- Mỗi lần chạy (kể cả chạy thử) ghi nhật ký với số bản ghi từng kho.
- Trích xuất gói: người có quyền đọc dữ liệu cá nhân nhận bản đầy đủ, người khác nhận bản làm mờ; mục đích bắt buộc, ghi nhật ký,
  B1 ký JWS trên mã băm bản trích xuất.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
import threading
import uuid

from b1.audit.service import Actor
from b1.datagov import catalog
from b1.datagov.export import derive
from b1.datagov.redact import Redactor
from b1.records.service import RecordError, _iso, _now

log = logging.getLogger(__name__)


class DataGovService:
    def __init__(self, settings, *, records, reports, telemetry, surveillance, monitor, audit, signer):
        self.s, self.records, self.reports, self.telemetry = settings, records, reports, telemetry
        self.surveillance, self.monitor, self.audit, self.signer = surveillance, monitor, audit, signer
        self.lock = threading.Lock()
        self._last_auto = 0.0
        pv = signer.key.private_numbers().private_value.to_bytes(32, "big")
        self._redact_key = hashlib.sha256(b"b1-redact|" + pv).digest()

    # ---------- danh mục, thời hạn ----------

    def days(self, cls: str) -> int | None:
        return getattr(self.s, f"retention_days_{cls}", None)

    def cutoff(self, cls: str, now: dt.datetime) -> dt.datetime | None:
        d = self.days(cls)
        return now - dt.timedelta(days=d) if d is not None else None

    def catalog(self) -> dict:
        return {"classes": [{"key": k, "description": v, "retention_days": self.days(k)} for k, v in catalog.CLASSES.items()],
                "stores": [{"store": k, "class": c, "service": svc, "on_expiry": e} for k, (c, svc, e) in catalog.STORES.items()],
                "audit_min_days": catalog.AUDIT_MIN_DAYS, "personal_keys": sorted(catalog.PERSONAL_KEYS),
                "purposes": [{"key": k, "label": v} for k, v in catalog.PURPOSES.items()]}

    def status(self, now: dt.datetime | None = None) -> dict:
        now = now or _now()
        tech, sec = self.cutoff("technical", now), self.cutoff("security", now)
        far = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
        rows = []
        for cls, cut, items in (("technical", tech, self.telemetry.retention_stats(tech or far)),
                                ("technical", tech, self.surveillance.retention_stats(tech or far)),
                                ("security", sec, self.monitor.retention_stats(sec or far))):
            for x in items:
                rows.append({**x, "class": cls, "cutoff": cut, "due": x["due"] if cut else None})
        for x in (self.records.retention_stats(sec), self.reports.retention_stats(sec)):
            rows.append({**x, "class": "security", "cutoff": sec, "action": "báo đến hạn, không tự xoá"})
        a = self.audit.stats()
        rows.append({**a, "class": "personal", "cutoff": None, "due": None, "action": "không xoá trước 5 năm",
                     "earliest_delete": a["oldest"] + dt.timedelta(days=catalog.AUDIT_MIN_DAYS) if a["oldest"] else None})
        for r in rows:
            for k in ("oldest", "cutoff", "earliest_delete"):
                if isinstance(r.get(k), dt.datetime):
                    r[k] = _iso(r[k])
        return {"at": _iso(now), "retention_days": {c: self.days(c) for c in catalog.CLASSES}, "stores": rows}

    def run(self, actor: Actor, *, dry_run: bool = True) -> dict:
        """Áp thời hạn lưu. Chạy thử chỉ đếm. Nhóm chưa chốt hạn thì bỏ qua."""
        with self.lock:
            now = _now()
            st = self.status(now)
            purged: dict = {}
            skipped = [c for c in ("technical", "security") if self.days(c) is None]
            if not dry_run:
                tech, sec = self.cutoff("technical", now), self.cutoff("security", now)
                if tech:
                    purged.update(self.telemetry.purge_before(tech, self.records.sealed_flights))
                    purged.update(self.surveillance.purge_before(tech))
                if sec:
                    purged.update(self.monitor.purge_before(sec))
            out = {"dry_run": dry_run, "at": _iso(now), "skipped_classes": skipped, "purged": purged,
                   "due": {r["store"]: r["due"] for r in st["stores"] if r.get("due")}, "status": st}
        self.audit.record(actor, "datagov.retention.run", target_type="datagov", target_id="retention",
                          detail={"dry_run": dry_run, "purged": purged, "due": out["due"], "skipped_classes": skipped,
                                  "retention_days": st["retention_days"]})
        return out

    def tick(self) -> None:
        """Tự áp thời hạn lưu mỗi `retention_interval_s` khi `retention_auto` bật."""
        if not getattr(self.s, "retention_auto", False):
            return
        t = _now().timestamp()
        if t - self._last_auto < self.s.retention_interval_s:
            return
        self._last_auto = t
        try:
            self.run(Actor(None, "system:b1"), dry_run=False)
        except Exception:  # noqa: BLE001
            log.exception("áp thời hạn lưu lỗi")

    # ---------- trích xuất ----------

    def export(self, actor: Actor, record_id: uuid.UUID, *, purpose: str, profile: str, personal_ok: bool,
               note: str | None = None) -> tuple[dict, bytes]:
        if purpose not in catalog.PURPOSES:
            raise RecordError(400, f"mục đích không có: {purpose}")
        if profile == "auto":
            profile = "full" if personal_ok else "redacted"
        if profile == "full" and not personal_ok:
            self.audit.record(actor, "records.flight_record.export", "denied", target_type="flight_record", target_id=str(record_id),
                              detail={"purpose": purpose, "profile": "full", "reason": "không có quyền đọc dữ liệu cá nhân"})
            raise RecordError(403, "bản đầy đủ cần quyền đọc dữ liệu cá nhân; dùng bản làm mờ")
        rec, data = self.records.blob(record_id)
        eid, now = str(uuid.uuid4()), _now()
        red = Redactor(self._redact_key, eid) if profile == "redacted" else None
        body, man = derive(rec, data, export_id=eid, purpose=purpose, purpose_label=catalog.PURPOSES[purpose], profile=profile,
                           exported_at=now, exported_by=actor.label, redactor=red)
        sha = hashlib.sha256(body).hexdigest()
        sig = self.signer.sign({"typ": "b1.flight-record-export", "iss": "b1", "iat": int(now.timestamp()), "export_id": eid,
                                "sha256": sha, "purpose": purpose, "profile": profile, "record_id": rec["id"],
                                "record_sha256": rec["sha256"]})
        out = {"export_id": eid, "record_id": rec["id"], "flight_id": rec["flight_id"], "version": rec["version"], "purpose": purpose,
               "profile": profile, "sha256": sha, "signature": sig, "size": len(body),
               "redacted_fields": man["redaction"]["fields"] if man["redaction"] else 0}
        self.audit.record(actor, "records.flight_record.export", target_type="flight_record", target_id=rec["id"],
                          detail={**{k: out[k] for k in ("export_id", "purpose", "profile", "sha256", "size", "redacted_fields")},
                                  "record_sha256": rec["sha256"], "note": note})
        return out, body
