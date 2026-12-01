"""F-10: gói hồ sơ chuyến bay (gói bằng chứng) niêm phong SHA-256."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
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


@router.get("/records/{record_id}")
def get_record(record_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    r = request.app.state.records.get(record_id)
    if r is None:
        raise HTTPException(404, "không có gói hồ sơ")
    return r


@router.get("/records/{record_id}/download", response_class=Response,
            responses={200: {"content": {"application/zip": {}}, "description": "Tệp ZIP, có manifest.json"}})
def download_record(record_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> Response:
    """Tệp ZIP của gói. B1 băm lại trước khi trả; mã băm ở header X-Record-SHA256. Mỗi lần tải được ghi nhật ký."""
    try:
        r, data = request.app.state.records.blob(record_id)
    except RecordError as e:
        raise _err(e)
    request.app.state.audit.record(p.actor(), "records.flight_record.download", target_type="flight_record", target_id=r["id"],
                                   detail={"sha256": r["sha256"]})
    name = f"B1-{r['flight_id'][:8]}-v{r['version']}.zip"
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Record-SHA256": r["sha256"]})


@router.get("/records/{record_id}/verify")
def verify_record(record_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    """Kiểm niêm phong: mã băm của tệp trong kho, chữ ký của B1, mã băm từng tệp theo manifest."""
    try:
        return request.app.state.records.verify(record_id)
    except RecordError as e:
        raise _err(e)
