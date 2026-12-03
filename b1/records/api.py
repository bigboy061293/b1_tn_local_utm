"""F-10: gói hồ sơ chuyến bay (gói bằng chứng) niêm phong SHA-256."""
from __future__ import annotations

import datetime as dt
import gzip
import json
import time
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from b1.auth import Principal, require
from b1.identity.roles import Perm
from b1.records.service import RecordError

router = APIRouter(prefix="/v1", tags=["Hồ sơ chuyến bay, bằng chứng"])


def _err(e: RecordError) -> HTTPException:
    return HTTPException(e.status, e.detail)


class RecordIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300, description="Lý do lập phiên bản mới, ví dụ có mẫu gửi bù muộn")


@router.post("/flights/{flight_id}/records", status_code=201)
def create_record(flight_id: uuid.UUID, body: RecordIn, request: Request, p: Principal = Depends(require(Perm.RECORD_MANAGE))) -> dict:
    """Lập một phiên bản gói hồ sơ mới cho chuyến. B1 tự lập phiên bản 1 sau hạ cánh; phiên bản cũ giữ nguyên."""
    try:
        return request.app.state.records.build(p.actor(), flight_id, body.reason)
    except RecordError as e:
        raise _err(e)


@router.get("/flights/{flight_id}/records")
def list_records(flight_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    return {"items": request.app.state.records.list(flight_id)}


@router.get("/records")
def recent_records(request: Request, limit: int = Query(default=50, ge=1, le=500),
                   p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    """Gói mới nhất của mỗi chuyến, mới trước (chọn chuyến để phát lại)."""
    return {"items": request.app.state.records.recent(limit)}


@router.get("/records/{record_id}")
def get_record(record_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    r = request.app.state.records.get(record_id)
    if r is None:
        raise HTTPException(404, "không có gói hồ sơ")
    return r


@router.get("/records/{record_id}/download", response_class=Response,
            responses={200: {"content": {"application/zip": {}}, "description": "Tệp ZIP, có manifest.json"}})
def download_record(record_id: uuid.UUID, request: Request, purpose: str = Query(description="Mục đích, xem GET /v1/data/catalog"),
                    p: Principal = Depends(require(Perm.PERSONAL_DATA_READ))) -> Response:
    """Tệp ZIP gốc niêm phong (có dữ liệu cá nhân, cần quyền đọc dữ liệu cá nhân; người khác dùng /export). B1 băm lại trước khi
    trả; mã băm ở header X-Record-SHA256. Mỗi lần tải được ghi nhật ký kèm mục đích."""
    from b1.datagov.catalog import PURPOSES
    if purpose not in PURPOSES:
        raise HTTPException(400, f"mục đích không có: {purpose}")
    try:
        r, data = request.app.state.records.blob(record_id)
    except RecordError as e:
        raise _err(e)
    request.app.state.audit.record(p.actor(), "records.flight_record.download", target_type="flight_record", target_id=r["id"],
                                   detail={"sha256": r["sha256"], "purpose": purpose})
    name = f"B1-{r['flight_id'][:8]}-v{r['version']}.zip"
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Record-SHA256": r["sha256"]})


@router.get("/records/{record_id}/replay", responses={200: {"description": "Dữ liệu phát lại dạng cột, 10 Hz"}})
def replay_record(record_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> Response:
    """Phát lại từ đúng gói này: telemetry lấy mẫu lại 10 Hz (cột `series`, khung thứ i ở t0 + i/10 giây), sự kiện, thời tiết,
    Remote ID trên cùng trục thời gian (`t_ms` tính từ t0). `open_ms`: thời gian B1 mở gói và dựng dữ liệu."""
    t = time.perf_counter()
    try:
        out = request.app.state.records.replay(record_id)
    except RecordError as e:
        raise _err(e)
    body = json.dumps({**out, "open_ms": round((time.perf_counter() - t) * 1000, 1)}, ensure_ascii=False,
                      separators=(",", ":")).encode()
    if "gzip" in request.headers.get("accept-encoding", ""):
        return Response(gzip.compress(body, 5), media_type="application/json", headers={"Content-Encoding": "gzip", "Vary": "Accept-Encoding"})
    return Response(body, media_type="application/json")


@router.get("/flights/{flight_id}/replay")
def replay_flight(flight_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> Response:
    """Phát lại từ phiên bản gói mới nhất của chuyến."""
    r = request.app.state.records.latest(flight_id)
    if r is None:
        raise HTTPException(404, "chuyến chưa có gói hồ sơ")
    return replay_record(uuid.UUID(r["id"]), request, p)


@router.get("/records/{record_id}/verify")
def verify_record(record_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    """Kiểm niêm phong: mã băm của tệp trong kho, chữ ký của B1, mã băm từng tệp theo manifest."""
    try:
        return request.app.state.records.verify(record_id)
    except RecordError as e:
        raise _err(e)


# ---------- báo cáo kết quả bay thử ----------

class ReportDraftIn(BaseModel):
    record_id: uuid.UUID | None = Field(default=None, description="Gói dùng cho báo cáo; bỏ trống là phiên bản mới nhất")


class ReportEditIn(BaseModel):
    objectives: str | None = Field(default=None, max_length=5000, description="Mục tiêu và phạm vi bay thử")
    conclusion: str | None = Field(default=None, max_length=5000, description="Kết luận")
    notes: dict[str, str] | None = Field(default=None, description="Ghi chú theo nhóm (khoá nhóm → văn bản; rỗng để xoá)")


class ReportSignIn(BaseModel):
    confirm: bool = Field(description="Xác nhận đã đọc toàn bộ báo cáo và giới hạn phép đo")


@router.post("/flights/{flight_id}/reports", status_code=201)
def draft_report(flight_id: uuid.UUID, body: ReportDraftIn, request: Request, p: Principal = Depends(require(Perm.REPORT_EDIT))) -> dict:
    """Lập phiên bản nháp mới (ví dụ dùng gói lập lại sau khi có mẫu gửi bù muộn). B1 tự lập nháp đầu tiên khi có gói."""
    try:
        return request.app.state.reports.draft(p.actor(), flight_id, body.record_id)
    except RecordError as e:
        raise _err(e)


@router.get("/reports")
def list_reports(request: Request, state: Literal["draft", "signed"] | None = None, flight_id: uuid.UUID | None = None,
                 limit: int = Query(default=100, ge=1, le=500), p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    return {"items": request.app.state.reports.list(flight_id=flight_id, state=state, limit=limit)}


@router.get("/reports/{report_id}")
def get_report(report_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    r = request.app.state.reports.get(report_id)
    if r is None:
        raise HTTPException(404, "không có báo cáo")
    return r


@router.patch("/reports/{report_id}")
def edit_report(report_id: uuid.UUID, body: ReportEditIn, request: Request, p: Principal = Depends(require(Perm.REPORT_EDIT))) -> dict:
    """Sửa phần văn bản của bản nháp. Số liệu do B1 tính từ gói, không sửa được."""
    try:
        return request.app.state.reports.edit(p.actor(), report_id, objectives=body.objectives, conclusion=body.conclusion,
                                              notes=body.notes)
    except RecordError as e:
        raise _err(e)


@router.post("/reports/{report_id}/sign")
def sign_report(report_id: uuid.UUID, body: ReportSignIn, request: Request, p: Principal = Depends(require(Perm.REPORT_SIGN))) -> dict:
    """Trưởng bộ phận ký (xác thực đa yếu tố). B1 dựng PDF, lưu kho ghi một lần, ký JWS; báo cáo đã ký không sửa được."""
    if not body.confirm:
        raise HTTPException(400, "cần xác nhận đã đọc báo cáo")
    try:
        return request.app.state.reports.sign(p.actor(), report_id)
    except RecordError as e:
        raise _err(e)


@router.get("/reports/{report_id}/pdf", response_class=Response,
            responses={200: {"content": {"application/pdf": {}}, "description": "PDF báo cáo đã ký"}})
def report_pdf(report_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> Response:
    try:
        r, data = request.app.state.reports.pdf(report_id)
    except RecordError as e:
        raise _err(e)
    name = f"BCKQ-{r['request_ref'] or r['flight_id'][:8]}-v{r['version']}.pdf"
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{name}"',
                                                                  "X-Report-SHA256": r["pdf_sha256"]})


# ---------- báo cáo tháng, báo cáo đột xuất (F-09) ----------

class PeriodReportIn(BaseModel):
    kind: Literal["monthly", "ad_hoc"]
    month: str | None = Field(default=None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="Báo cáo tháng: YYYY-MM (giờ Việt Nam)")
    start: dt.datetime | None = Field(default=None, description="Báo cáo đột xuất: đầu kỳ (có múi giờ)")
    end: dt.datetime | None = Field(default=None, description="Báo cáo đột xuất: cuối kỳ (không gồm)")
    reason: str | None = Field(default=None, max_length=500, description="Báo cáo đột xuất: ai yêu cầu, vì sao (bắt buộc)")


class PeriodReportEditIn(BaseModel):
    summary: str | None = Field(default=None, max_length=10000, description="Tóm tắt, đánh giá chung của kỳ")
    notes: dict[str, str] | None = Field(default=None, description="Ghi chú theo nhóm (khoá nhóm → văn bản; rỗng để xoá)")


@router.post("/period-reports", status_code=201)
def create_period_report(body: PeriodReportIn, request: Request, p: Principal = Depends(require(Perm.REPORT_EDIT))) -> dict:
    """Lập báo cáo tháng hoặc đột xuất. Báo cáo tháng đã có bản nháp thì tính lại số liệu; đã ký thì 409."""
    try:
        return request.app.state.period_reports.create(p.actor(), kind=body.kind, month=body.month, start=body.start,
                                                       end=body.end, reason=body.reason)
    except RecordError as e:
        raise _err(e)


@router.get("/period-reports")
def list_period_reports(request: Request, kind: Literal["monthly", "ad_hoc"] | None = None,
                        state: Literal["draft", "signed"] | None = None, limit: int = Query(default=100, ge=1, le=500),
                        p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    return {"items": request.app.state.period_reports.list(kind=kind, state=state, limit=limit)}


@router.get("/period-reports/{report_id}")
def get_period_report(report_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    r = request.app.state.period_reports.get(report_id)
    if r is None:
        raise HTTPException(404, "không có báo cáo")
    return r


@router.patch("/period-reports/{report_id}")
def edit_period_report(report_id: uuid.UUID, body: PeriodReportEditIn, request: Request,
                       p: Principal = Depends(require(Perm.REPORT_EDIT))) -> dict:
    """Sửa tóm tắt, ghi chú của bản nháp. Số liệu do B1 tính, không sửa được."""
    try:
        return request.app.state.period_reports.edit(p.actor(), report_id, summary=body.summary, notes=body.notes)
    except RecordError as e:
        raise _err(e)


@router.post("/period-reports/{report_id}/refresh")
def refresh_period_report(report_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.REPORT_EDIT))) -> dict:
    """Tính lại số liệu của bản nháp (ví dụ sau khi có báo cáo sự cố gửi muộn)."""
    try:
        return request.app.state.period_reports.refresh(p.actor(), report_id)
    except RecordError as e:
        raise _err(e)


@router.post("/period-reports/{report_id}/sign")
def sign_period_report(report_id: uuid.UUID, body: ReportSignIn, request: Request,
                       p: Principal = Depends(require(Perm.REPORT_SIGN))) -> dict:
    """Trưởng bộ phận ký (xác thực đa yếu tố). B1 tính lại số liệu, dựng PDF, lưu kho ghi một lần, ký JWS."""
    if not body.confirm:
        raise HTTPException(400, "cần xác nhận đã đọc báo cáo")
    try:
        return request.app.state.period_reports.sign(p.actor(), report_id)
    except RecordError as e:
        raise _err(e)


@router.get("/period-reports/{report_id}/pdf", response_class=Response,
            responses={200: {"content": {"application/pdf": {}}, "description": "PDF báo cáo đã ký"}})
def period_report_pdf(report_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> Response:
    try:
        r, data = request.app.state.period_reports.pdf(report_id)
    except RecordError as e:
        raise _err(e)
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="{r["ref"]}.pdf"',
                                                                  "X-Report-SHA256": r["pdf_sha256"]})
