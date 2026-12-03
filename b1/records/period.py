"""Báo cáo tháng và báo cáo đột xuất (F-09).

- **Báo cáo tháng** (`BCT-YYYY-MM`): kỳ là một tháng theo giờ Việt Nam. Ngày đầu tháng, B1 tự lập nháp cho tháng trước.
- **Báo cáo đột xuất** (`BCDX-YYYYMMDD-xxxx`): kỳ tuỳ chọn (≤366 ngày), bắt buộc ghi ai yêu cầu và vì sao.
- Số liệu do B1 tính qua `period_stats(since, until)` của từng dịch vụ (chuyến bay, xếp lịch, vùng trời, cảnh báo, lệnh dừng,
  sự cố, báo cáo bay thử, nhật ký truy vết). Người viết thêm tóm tắt và ghi chú; tính lại được khi còn là nháp.
- Trưởng bộ phận ký (xác thực đa yếu tố): B1 dựng PDF, lưu kho ghi một lần, ký JWS. PDF có mã băm đầu chuỗi nhật ký truy vết
  lúc ký, để công bố mốc ra ngoài B1 (AT-10).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import threading
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from b1.audit.service import SYSTEM, Actor
from b1.records.models import PeriodReport
from b1.records.service import RecordError, _iso, _now

VN = dt.timezone(dt.timedelta(hours=7))
MAX_AD_HOC_DAYS = 366

GROUPS = [
    ("flights", "Chuyến bay và cho phép cất cánh"),
    ("scheduling", "Yêu cầu bay và xếp lịch"),
    ("airspace", "Kích hoạt khối vùng trời"),
    ("alerts", "Cảnh báo và giám sát tuân thủ"),
    ("control", "Lệnh dừng, lệnh tới phương tiện, nhiệm vụ an ninh – quốc phòng"),
    ("incidents", "Sự cố"),
    ("test_reports", "Báo cáo kết quả bay thử"),
    ("audit", "Nhật ký truy vết"),
]

LABELS = {
    "flights": "Số chuyến", "flights_by_state": "Theo trạng thái", "takeoff_clearances": "Cho phép cất cánh đã ký",
    "clearances_revoked": "Cho phép bị rút", "requests_received": "Yêu cầu nhận", "requests_by_status": "Theo trạng thái",
    "blocks": "Lần chặn (thiếu hồ sơ, xung đột…)", "blocks_by_rule": "Theo quy tắc", "activations": "Gói kích hoạt",
    "activations_by_state": "Theo trạng thái", "activated": "Lần kích hoạt", "activated_by_block": "Theo khối",
    "alerts": "Cảnh báo", "alerts_by_kind": "Theo loại", "alerts_by_severity": "Theo mức", "ack_time": "Thời gian tới khi xác nhận",
    "stop_orders": "Lệnh dừng", "stop_orders_by_level": "Theo cấp", "commands": "Lệnh tới phương tiện",
    "commands_by_kind": "Theo loại", "commands_by_state": "Theo trạng thái", "command_ack_time": "Thời gian phương tiện xác nhận",
    "missions": "Nhiệm vụ an ninh – quốc phòng", "incidents": "Sự cố", "incidents_by_kind": "Theo loại",
    "submitted": "Đã gửi báo cáo", "submitted_on_time": "Gửi đúng hạn", "items": "Danh sách", "test_reports": "Báo cáo lập nháp",
    "signed": "Đã ký", "signed_late": "Ký trễ hạn", "unsigned": "Chưa ký", "events": "Bản ghi trong kỳ",
    "denied": "Lần bị từ chối", "chain_ok": "Chuỗi mã băm nguyên vẹn", "chain_records": "Tổng bản ghi lúc lập",
    "chain_head": "Mã băm đầu chuỗi lúc lập", "first_bad_seq": "Bản ghi đầu tiên bị sửa", "n": "Số lần", "p50_s": "Trung vị (s)",
    "p95_s": "Phân vị 95 (s)", "max_s": "Lớn nhất (s)", "error": "Lỗi",
}


def month_period(month: str) -> tuple[dt.datetime, dt.datetime]:
    """'2026-11' → [01/11 00:00, 01/12 00:00) giờ Việt Nam, đổi sang UTC."""
    y, m = (int(x) for x in month.split("-"))
    start = dt.datetime(y, m, 1, tzinfo=VN)
    end = dt.datetime(y + (m == 12), m % 12 + 1, 1, tzinfo=VN)
    return start.astimezone(dt.timezone.utc), end.astimezone(dt.timezone.utc)


def period_out(r: PeriodReport, full: bool = True) -> dict:
    d = {"id": str(r.id), "ref": r.ref, "kind": r.kind, "period_start": _iso(r.period_start), "period_end": _iso(r.period_end),
         "reason": r.reason, "state": r.state, "computed_at": _iso(r.computed_at), "created_by_label": r.created_by_label,
         "created_at": _iso(r.created_at), "edited_by_label": r.edited_by_label, "edited_at": _iso(r.edited_at),
         "signed_by": r.signed_by and str(r.signed_by), "signed_by_label": r.signed_by_label, "signed_at": _iso(r.signed_at),
         "pdf_sha256": r.pdf_sha256, "signature": r.signature}
    if full:
        d.update({"groups": [{"key": k, "title": t} for k, t in GROUPS], "content": r.content, "text": r.text_ or {},
                  "labels": LABELS})
    return d


class PeriodReportService:
    def __init__(self, sm: sessionmaker[Session], records, signer, audit, *, sources: dict):
        """`sources`: tên nhóm → dịch vụ có `period_stats(since, until)`."""
        self.sm, self.records, self.signer, self.audit, self.sources = sm, records, signer, audit, sources
        self.lock = threading.Lock()
        self._last_tick = dt.datetime.min.replace(tzinfo=dt.timezone.utc)

    # ---------- số liệu ----------

    def compute(self, since: dt.datetime, until: dt.datetime) -> dict:
        out = {}
        for key, _ in GROUPS:
            src = self.sources.get(key)
            try:
                out[key] = src.period_stats(since, until) if src is not None else {"error": "chưa nối dịch vụ"}
            except Exception as e:  # noqa: BLE001  một nhóm lỗi không làm hỏng cả báo cáo; ghi rõ trong nhóm
                out[key] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
        return out

    # ---------- lập, tính lại, sửa ----------

    def create(self, actor: Actor, *, kind: str, month: str | None = None, start: dt.datetime | None = None,
               end: dt.datetime | None = None, reason: str | None = None) -> dict:
        now = _now()
        if kind == "monthly":
            if not month:
                raise RecordError(400, "báo cáo tháng cần tháng (YYYY-MM)")
            try:
                since, until = month_period(month)
            except ValueError:
                raise RecordError(400, "tháng không hợp lệ, dạng YYYY-MM") from None
            if since > now:
                raise RecordError(400, "tháng chưa bắt đầu")
            ref = f"BCT-{month}"
        elif kind == "ad_hoc":
            if not (start and end and reason and reason.strip()):
                raise RecordError(400, "báo cáo đột xuất cần thời điểm đầu, cuối và lý do (ai yêu cầu, vì sao)")
            since, until = start.astimezone(dt.timezone.utc), end.astimezone(dt.timezone.utc)
            if until <= since or (until - since).days > MAX_AD_HOC_DAYS:
                raise RecordError(400, f"kỳ báo cáo phải dương và không quá {MAX_AD_HOC_DAYS} ngày")
            ref = f"BCDX-{now.astimezone(VN):%Y%m%d}-{uuid.uuid4().hex[:4].upper()}"
        else:
            raise RecordError(400, "loại báo cáo: monthly | ad_hoc")
        with self.lock:
            with self.sm() as s:
                old = s.scalar(select(PeriodReport).where(PeriodReport.ref == ref))
                if old is not None:
                    if old.state == "signed":
                        raise RecordError(409, f"{ref} đã ký; cần đính chính thì lập báo cáo đột xuất")
                    return self._refresh(actor, old.id)
            content = self.compute(since, until)
            r = PeriodReport(ref=ref, kind=kind, period_start=since, period_end=until, reason=(reason or "").strip()[:500] or None,
                             content=content, computed_at=_now(), text_={}, created_by_label=actor.label[:200], created_at=now)
            with self.sm() as s:
                s.add(r)
                try:
                    s.commit()
                except IntegrityError:
                    raise RecordError(409, f"{ref} vừa được lập") from None
                out = period_out(r)
        self.audit.record(actor, "records.period_report.create", target_type="period_report", target_id=out["id"],
                          detail={"ref": ref, "kind": kind, "period_start": out["period_start"], "period_end": out["period_end"],
                                  "reason": out["reason"]})
        return out

    def _refresh(self, actor: Actor, report_id: uuid.UUID) -> dict:
        with self.sm() as s:
            r = s.get(PeriodReport, report_id, with_for_update=True)
            content = self.compute(r.period_start, r.period_end)
            r.content, r.computed_at = content, _now()
            s.commit()
            out = period_out(r)
        self.audit.record(actor, "records.period_report.refresh", target_type="period_report", target_id=out["id"],
                          detail={"ref": out["ref"]})
        return out

    def refresh(self, actor: Actor, report_id: uuid.UUID) -> dict:
        with self.lock:
            with self.sm() as s:
                r = s.get(PeriodReport, report_id)
                if r is None:
                    raise RecordError(404, "không có báo cáo")
                if r.state != "draft":
                    raise RecordError(409, "báo cáo đã ký")
            return self._refresh(actor, report_id)

    def edit(self, actor: Actor, report_id: uuid.UUID, *, summary: str | None, notes: dict | None) -> dict:
        with self.sm() as s:
            r = s.get(PeriodReport, report_id, with_for_update=True)
            if r is None:
                raise RecordError(404, "không có báo cáo")
            if r.state != "draft":
                raise RecordError(409, "báo cáo đã ký")
            before = dict(r.text_ or {})
            t = dict(before)
            if summary is not None:
                t["summary"] = summary
            if notes is not None:
                keys = {k for k, _ in GROUPS}
                bad = set(notes) - keys
                if bad:
                    raise RecordError(400, f"nhóm không có: {', '.join(sorted(bad))}")
                n = dict(t.get("notes") or {})
                n.update({k: v for k, v in notes.items() if v})
                for k in [k for k, v in notes.items() if not v]:
                    n.pop(k, None)
                t["notes"] = n
            r.text_, r.edited_by_label, r.edited_at = t, actor.label[:200], _now()
            s.commit()
            out = period_out(r)
        self.audit.record(actor, "records.period_report.edit", target_type="period_report", target_id=out["id"], before=before, after=t)
        return out

    # ---------- ký ----------

    def sign(self, actor: Actor, report_id: uuid.UUID) -> dict:
        with self.lock:
            with self.sm() as s:
                r = s.get(PeriodReport, report_id)
                if r is None:
                    raise RecordError(404, "không có báo cáo")
                if r.state != "draft":
                    raise RecordError(409, "báo cáo đã ký")
                if not (r.text_ or {}).get("summary", "").strip():
                    raise RecordError(409, "cần viết tóm tắt trước khi ký")
            cur = self._refresh(actor, report_id)  # ký trên số liệu mới nhất, gồm mốc đầu chuỗi nhật ký lúc ký
            now = _now()
            pdf = render_pdf({**cur, "state": "signed", "signed_by_label": actor.label, "signed_at": _iso(now)})
            pdf_sha = hashlib.sha256(pdf).hexdigest()
            key = f"period-reports/{cur['ref']}-{cur['id']}.pdf"
            self.records.store.put(key, pdf)
            content_sha = hashlib.sha256(json.dumps({"content": cur["content"], "text": cur["text"]}, sort_keys=True,
                                                    ensure_ascii=False, default=str).encode()).hexdigest()
            sig = self.signer.sign({"typ": "b1.period-report", "iss": "b1", "iat": int(now.timestamp()), "report_id": cur["id"],
                                    "ref": cur["ref"], "period_start": cur["period_start"], "period_end": cur["period_end"],
                                    "pdf_sha256": pdf_sha, "content_sha256": content_sha,
                                    "audit_head": (cur["content"].get("audit") or {}).get("chain_head"), "signed_by": str(actor.id)})
            with self.sm() as s:
                r = s.get(PeriodReport, report_id, with_for_update=True)
                if r.state != "draft" or (r.text_ or {}) != cur["text"]:
                    raise RecordError(409, "báo cáo vừa thay đổi; xem lại rồi ký")
                r.state, r.signed_by, r.signed_by_label, r.signed_at = "signed", actor.id, actor.label[:200], now
                r.pdf_key, r.pdf_sha256, r.signature = key, pdf_sha, sig
                s.commit()
                out = period_out(r)
        self.audit.record(actor, "records.period_report.sign", target_type="period_report", target_id=out["id"],
                          detail={"ref": out["ref"], "pdf_sha256": pdf_sha,
                                  "audit_head": (out["content"].get("audit") or {}).get("chain_head")})
        return out

    def pdf(self, report_id: uuid.UUID) -> tuple[dict, bytes]:
        with self.sm() as s:
            r = s.get(PeriodReport, report_id)
            if r is None:
                raise RecordError(404, "không có báo cáo")
            if r.state != "signed":
                raise RecordError(409, "báo cáo chưa ký")
            out, key = period_out(r, full=False), r.pdf_key
        data = self.records.store.get(key)
        if hashlib.sha256(data).hexdigest() != out["pdf_sha256"]:
            raise RecordError(409, "PDF trong kho không khớp mã băm đã ký")
        return out, data

    # ---------- đọc ----------

    def get(self, report_id: uuid.UUID) -> dict | None:
        with self.sm() as s:
            r = s.get(PeriodReport, report_id)
            return period_out(r) if r else None

    def list(self, *, kind: str | None = None, state: str | None = None, limit: int = 100) -> list[dict]:
        with self.sm() as s:
            q = select(PeriodReport).order_by(PeriodReport.period_start.desc(), PeriodReport.created_at.desc()).limit(limit)
            if kind:
                q = q.where(PeriodReport.kind == kind)
            if state:
                q = q.where(PeriodReport.state == state)
            return [period_out(r, full=False) for r in s.scalars(q)]

    # ---------- tự lập nháp báo cáo tháng ----------

    def tick(self) -> None:
        """Vòng kiểm định kỳ, thực chạy tối đa mỗi 10 phút: đã sang tháng mới mà chưa có nháp tháng trước thì lập."""
        now = _now()
        if (now - self._last_tick).total_seconds() < 600:
            return
        self._last_tick = now
        local = now.astimezone(VN)
        prev = (local.replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")
        with self.sm() as s:
            if s.scalar(select(PeriodReport.id).where(PeriodReport.ref == f"BCT-{prev}")) is not None:
                return
        self.create(SYSTEM, kind="monthly", month=prev)


def render_pdf(report: dict) -> bytes:
    """PDF báo cáo theo kỳ: từng nhóm số liệu, ghi chú, tóm tắt, người ký, mã băm đầu chuỗi nhật ký."""
    from xml.sax.saxutils import escape

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    from b1.records.pack import _font
    font = _font()
    st = getSampleStyleSheet()
    for k in ("Title", "Heading2", "BodyText"):
        st[k].fontName = font
    small = st["BodyText"].clone("small", fontSize=8, leading=10)
    buf = io.BytesIO()
    title = ("Báo cáo tháng " if report["kind"] == "monthly" else "Báo cáo đột xuất ") + report["ref"]
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
                            title=title, author="B1", creator="B1", producer="B1", invariant=1)
    fmt = lambda t: dt.datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(VN).strftime("%d/%m/%Y %H:%M")  # noqa: E731
    body = [Paragraph(escape(title), st["Title"]),
            Paragraph(f"Kỳ: {fmt(report['period_start'])} đến {fmt(report['period_end'])} (giờ Việt Nam). "
                      f"Số liệu tính lúc {fmt(report['computed_at'])}.", small)]
    if report.get("reason"):
        body.append(Paragraph("<b>Lý do lập:</b> " + escape(report["reason"]), st["BodyText"]))
    body += [Spacer(1, 3 * mm), Paragraph("Tóm tắt", st["Heading2"]),
             Paragraph(escape(report["text"].get("summary") or "—"), st["BodyText"])]

    def kv(d: dict, depth: int = 0) -> list:
        out = []
        for k, v in d.items():
            label = escape(LABELS.get(k, k))
            pad = "&nbsp;" * 4 * depth
            if isinstance(v, dict):
                out.append(Paragraph(f"{pad}<b>{label}</b>" + ("" if v else ": không có"), st["BodyText"]))
                out += kv(v, depth + 1)
            elif isinstance(v, list):
                out.append(Paragraph(f"{pad}<b>{label}</b>: {len(v)}", st["BodyText"]))
                out += [Paragraph("&nbsp;" * 4 * (depth + 1) + "• " + escape(", ".join(f"{a}: {b}" for a, b in x.items()
                                                                                       if b is not None)), small)
                        for x in v if isinstance(x, dict)]
            else:
                val = "có" if v is True else "không" if v is False else "—" if v is None else str(v)
                out.append(Paragraph(f"{pad}{label}: {escape(val)}", st["BodyText"]))
        return out

    for i, (key, gtitle) in enumerate(GROUPS, 1):
        body += [Spacer(1, 3 * mm), Paragraph(f"{i}. {gtitle}", st["Heading2"])]
        body += kv(report["content"].get(key) or {}) or [Paragraph("Không có dữ liệu.", st["BodyText"])]
        note = (report["text"].get("notes") or {}).get(key)
        if note:
            body.append(Paragraph("<i>Ghi chú:</i> " + escape(note), st["BodyText"]))
    head = (report["content"].get("audit") or {}).get("chain_head")
    body += [Spacer(1, 6 * mm),
             Paragraph(f"Mốc nhật ký truy vết lúc ký: {escape(str((report['content'].get('audit') or {}).get('chain_records')))} bản ghi, "
                       f"mã băm đầu chuỗi {escape(str(head))}. Đối chiếu bằng GET /v1/audit/verify.", small),
             Paragraph(f"Lập: {escape(report['created_by_label'])} lúc {fmt(report['created_at'])}. Ký: "
                       f"{escape(report.get('signed_by_label') or '')} lúc {fmt(report['signed_at']) if report.get('signed_at') else '—'}.",
                       small),
             Paragraph("Chữ ký của hệ thống B1 gắn với người ký qua danh tính đã xác thực đa yếu tố; chưa phải chữ ký số theo Luật "
                       "Giao dịch điện tử.", small)]
    doc.build(body)
    return buf.getvalue()
