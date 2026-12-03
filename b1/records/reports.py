"""Báo cáo kết quả bay thử (F-10, Mục 4.6): nháp tự động ≤1 giờ sau hạ cánh, ký ≤3 ngày làm việc (năm thứ nhất).

- Khi có gói hồ sơ của chuyến (B1 tự lập sau hạ cánh), B1 lập ngay bản nháp từ đúng gói đó: số liệu 11 nhóm (b1/records/report.py).
- Kỹ thuật viên bay thử, Trưởng bộ phận viết mục tiêu, kết luận, ghi chú từng nhóm. Trưởng bộ phận ký (xác thực đa yếu tố):
  B1 dựng PDF, lưu kho ghi một lần, ký JWS trên (báo cáo, chuyến, phiên bản, mã băm gói, mã băm PDF, mã băm nội dung).
- Hạn ký: `report_due_working_days` ngày làm việc kể từ lúc hạ cánh (thứ Bảy, Chủ nhật không tính; chưa trừ ngày lễ).
  Còn dưới 1 ngày: cảnh báo; quá hạn: nguy cấp (`TEST_REPORT_DUE`).
- Phát lại từ báo cáo dùng đúng gói báo cáo đã dùng (`record_id`).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import threading
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from b1.audit.service import Actor
from b1.records import report as rpt
from b1.records.models import TestReport
from b1.records.service import RecordError, _iso, _now

log = logging.getLogger(__name__)


def add_working_days(t: dt.datetime, n: int) -> dt.datetime:
    """Cộng n ngày làm việc (bỏ thứ Bảy, Chủ nhật theo giờ Việt Nam), giữ nguyên giờ trong ngày."""
    vn = dt.timezone(dt.timedelta(hours=7))
    x = t.astimezone(vn)
    while n > 0:
        x += dt.timedelta(days=1)
        if x.weekday() < 5:
            n -= 1
    return x.astimezone(dt.timezone.utc)


def report_out(r: TestReport, full: bool = True) -> dict:
    now = _now()
    d = {"id": str(r.id), "flight_id": str(r.flight_id), "version": r.version, "record_id": str(r.record_id),
         "record_sha256": r.record_sha256, "state": r.state, "landed_at": _iso(r.landed_at), "draft_at": _iso(r.draft_at),
         "due_at": _iso(r.due_at), "overdue": r.state == "draft" and now > r.due_at,
         "draft_after_landing_s": round((r.draft_at - r.landed_at).total_seconds(), 1) if r.landed_at else None,
         "signed_after_landing_s": round((r.signed_at - r.landed_at).total_seconds(), 1) if r.landed_at and r.signed_at else None,
         "request_ref": r.content["general"].get("request_ref"), "uas_id": r.content["general"].get("uas_id"),
         "edited_by_label": r.edited_by_label, "edited_at": _iso(r.edited_at), "signed_by": r.signed_by and str(r.signed_by),
         "signed_by_label": r.signed_by_label, "signed_at": _iso(r.signed_at), "pdf_sha256": r.pdf_sha256, "signature": r.signature}
    if full:
        d.update({"groups": [{"key": k, "title": t} for k, t in rpt.GROUPS], "content": r.content, "text": r.text_ or {},
                  "labels": rpt.LABELS})
    return d


class ReportService:
    def __init__(self, sm: sessionmaker[Session], settings, records, monitor, signer, audit):
        self.sm, self.s, self.records, self.monitor, self.signer, self.audit = sm, settings, records, monitor, signer, audit
        self.lock = threading.Lock()
        self._last_tick = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
        records.listeners.append(self.on_record)

    # ---------- nháp ----------

    def on_record(self, rec: dict) -> None:
        """Gói hồ sơ mới: lập nháp nếu chuyến chưa có báo cáo (gói lập lại sau khi đã có báo cáo thì không tự lập)."""
        try:
            with self.sm() as s:
                if s.scalar(select(TestReport.id).where(TestReport.flight_id == uuid.UUID(rec["flight_id"])).limit(1)):
                    return
            self.draft(Actor(None, "system:b1"), uuid.UUID(rec["flight_id"]), uuid.UUID(rec["id"]))
        except Exception:  # noqa: BLE001
            log.exception("lập nháp báo cáo cho gói %s lỗi", rec.get("id"))

    def draft(self, actor: Actor, flight_id: uuid.UUID, record_id: uuid.UUID | None = None) -> dict:
        rec = self.records.get(record_id) if record_id else self.records.latest(flight_id)
        if rec is None or rec["flight_id"] != str(flight_id):
            raise RecordError(404, "chuyến chưa có gói hồ sơ")
        _, data = self.records.blob(uuid.UUID(rec["id"]))
        content = rpt.compute(rec, data, centerline=getattr(self.monitor, "centerline", None),
                              normal_m=self.s.normal_half_width_m, contingency_m=self.s.contingency_half_width_m)
        land = content["flight"].get("landing") or rec["window_end"]
        landed = dt.datetime.fromisoformat(land.replace("Z", "+00:00")) if land else None
        now = _now()
        with self.lock, self.sm() as s:
            version = (s.scalar(select(func.max(TestReport.version)).where(TestReport.flight_id == flight_id)) or 0) + 1
            r = TestReport(flight_id=flight_id, version=version, record_id=uuid.UUID(rec["id"]), record_sha256=rec["sha256"], state="draft",
                           landed_at=landed, draft_at=now, due_at=add_working_days(landed or now, self.s.report_due_working_days),
                           content=content, text_={"objectives": "", "conclusion": "", "notes": {}})
            s.add(r)
            s.commit()
            out = report_out(r)
        self.audit.record(actor, "records.test_report.draft", target_type="test_report", target_id=out["id"],
                          after={k: out[k] for k in ("flight_id", "version", "record_id", "record_sha256", "due_at")})
        return out

    def edit(self, actor: Actor, report_id: uuid.UUID, *, objectives: str | None, conclusion: str | None, notes: dict | None) -> dict:
        with self.lock, self.sm() as s:
            r = s.get(TestReport, report_id, with_for_update=True)
            if r is None:
                raise RecordError(404, "không có báo cáo")
            if r.state != "draft":
                raise RecordError(409, "báo cáo đã ký; lập phiên bản mới để đính chính")
            before = dict(r.text_ or {})
            t = {"objectives": before.get("objectives", ""), "conclusion": before.get("conclusion", ""), "notes": dict(before.get("notes") or {})}
            if objectives is not None:
                t["objectives"] = objectives
            if conclusion is not None:
                t["conclusion"] = conclusion
            for k, v in (notes or {}).items():
                if k not in dict(rpt.GROUPS):
                    raise RecordError(400, f"nhóm không có: {k}")
                if v:
                    t["notes"][k] = v
                else:
                    t["notes"].pop(k, None)
            r.text_, r.edited_by_label, r.edited_at = t, actor.label[:200], _now()
            s.commit()
            out = report_out(r)
        self.audit.record(actor, "records.test_report.edit", target_type="test_report", target_id=out["id"], before=before, after=t)
        return out

    # ---------- ký ----------

    def sign(self, actor: Actor, report_id: uuid.UUID) -> dict:
        with self.lock:
            with self.sm() as s:
                r = s.get(TestReport, report_id)
                if r is None:
                    raise RecordError(404, "không có báo cáo")
                if r.state != "draft":
                    raise RecordError(409, "báo cáo đã ký")
                if not (r.text_ or {}).get("objectives", "").strip() or not (r.text_ or {}).get("conclusion", "").strip():
                    raise RecordError(409, "cần viết mục tiêu và kết luận trước khi ký")
                cur = report_out(r)
            now = _now()
            draft = {**cur, "state": "signed", "signed_by_label": actor.label, "signed_at": _iso(now)}
            pdf = rpt.pdf(draft)
            pdf_sha = hashlib.sha256(pdf).hexdigest()
            key = f"reports/{cur['flight_id']}/v{cur['version']:03d}-{cur['id']}.pdf"
            self.records.store.put(key, pdf)
            content_sha = hashlib.sha256(json.dumps({"content": cur["content"], "text": cur["text"]}, sort_keys=True,
                                                    ensure_ascii=False, default=str).encode()).hexdigest()
            sig = self.signer.sign({"typ": "b1.test-report", "iss": "b1", "iat": int(now.timestamp()), "report_id": cur["id"],
                                    "flight_id": cur["flight_id"], "version": cur["version"], "record_sha256": cur["record_sha256"],
                                    "pdf_sha256": pdf_sha, "content_sha256": content_sha, "signed_by": str(actor.id)})
            with self.sm() as s:
                r = s.get(TestReport, report_id, with_for_update=True)
                if r.state != "draft" or report_out(r)["text"] != cur["text"]:
                    raise RecordError(409, "báo cáo vừa thay đổi; xem lại rồi ký")
                r.state, r.signed_by, r.signed_by_label, r.signed_at = "signed", actor.id, actor.label[:200], now
                r.pdf_key, r.pdf_sha256, r.signature = key, pdf_sha, sig
                s.commit()
                out = report_out(r)
        self.monitor.resolve_condition(uuid.UUID(out["flight_id"]), "TEST_REPORT_DUE", None)
        self.audit.record(actor, "records.test_report.sign", target_type="test_report", target_id=out["id"],
                          detail={"pdf_sha256": pdf_sha, "record_sha256": out["record_sha256"], "late": out["signed_at"] > out["due_at"]})
        return out

    def pdf(self, report_id: uuid.UUID) -> tuple[dict, bytes]:
        with self.sm() as s:
            r = s.get(TestReport, report_id)
            if r is None:
                raise RecordError(404, "không có báo cáo")
            if r.state != "signed":
                raise RecordError(409, "báo cáo chưa ký")
            out, key = report_out(r, full=False), r.pdf_key
        data = self.records.store.get(key)
        if hashlib.sha256(data).hexdigest() != out["pdf_sha256"]:
            raise RecordError(409, "PDF trong kho không khớp mã băm đã ký")
        return out, data

    # ---------- đọc ----------

    def get(self, report_id: uuid.UUID) -> dict | None:
        with self.sm() as s:
            r = s.get(TestReport, report_id)
            return report_out(r) if r else None

    def list(self, *, flight_id: uuid.UUID | None = None, state: str | None = None, limit: int = 100) -> list[dict]:
        with self.sm() as s:
            q = select(TestReport).order_by(TestReport.draft_at.desc()).limit(limit)
            if flight_id:
                q = q.where(TestReport.flight_id == flight_id)
            if state:
                q = q.where(TestReport.state == state)
            return [report_out(r, full=False) for r in s.scalars(q)]

    def retention_stats(self, cutoff: dt.datetime | None) -> dict:
        with self.sm() as s:
            n, oldest = s.execute(select(func.count(), func.min(TestReport.draft_at))).one()
            due = s.scalar(select(func.count()).select_from(TestReport).where(TestReport.draft_at < cutoff)) if cutoff else None
        return {"store": "records.test_report", "rows": n, "oldest": oldest, "due": due}

    # ---------- nhắc hạn ----------

    def tick(self) -> None:
        """Gọi theo vòng kiểm định kỳ; thực chạy tối đa mỗi 10 giây."""
        from b1.monitoring.rules import Condition
        now = _now()
        if (now - self._last_tick).total_seconds() < 10:
            return
        self._last_tick = now
        with self.sm() as s:
            rows = list(s.scalars(select(TestReport).where(TestReport.state == "draft", TestReport.due_at < now + dt.timedelta(days=1))))
        for r in rows:
            left = (r.due_at - now).total_seconds()
            ref = r.content["general"].get("request_ref") or str(r.flight_id)
            sev = "critical" if left <= 0 else "warning"
            msg = (f"Báo cáo kết quả bay thử {ref} quá hạn ký {-left / 3600:.0f} giờ" if left <= 0
                   else f"Báo cáo kết quả bay thử {ref} cần ký trong {left / 3600:.0f} giờ")
            if not self.monitor.is_open(r.flight_id, "TEST_REPORT_DUE") or sev == "critical":
                self.monitor.raise_condition(Condition("TEST_REPORT_DUE", sev, msg, data={"report_id": str(r.id), "due_at": _iso(r.due_at)}),
                                             r.flight_id)

    # ---------- số liệu theo kỳ (F-09) ----------

    def period_stats(self, since: dt.datetime, until: dt.datetime) -> dict:
        """Báo cáo kết quả bay thử lập nháp trong kỳ: đã ký, ký trễ hạn."""
        with self.sm() as s:
            rows = s.execute(select(TestReport.state, TestReport.signed_at, TestReport.due_at).where(
                TestReport.draft_at >= since, TestReport.draft_at < until)).all()
        signed = [r for r in rows if r.state == "signed"]
        return {"test_reports": len(rows), "signed": len(signed), "signed_late": sum(1 for r in signed if r.signed_at > r.due_at),
                "unsigned": len(rows) - len(signed)}
