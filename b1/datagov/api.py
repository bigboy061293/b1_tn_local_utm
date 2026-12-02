"""F-11: danh mục dữ liệu, thời hạn lưu, trích xuất gói hồ sơ có kiểm soát quyền."""
from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from b1.auth import Principal, has, require
from b1.datagov.catalog import PURPOSES
from b1.identity.roles import Perm
from b1.records.service import RecordError

router = APIRouter(prefix="/v1", tags=["Quản lý dữ liệu"])

Purpose = Literal[tuple(PURPOSES)]  # type: ignore[valid-type]


@router.get("/data/catalog")
def data_catalog(request: Request, p: Principal = Depends(require(Perm.DATA_MANAGE, Perm.AUDIT_READ, Perm.FLIGHT_READ_ALL))) -> dict:
    """Ba nhóm dữ liệu, kho thuộc nhóm nào, thời hạn lưu đang cấu hình, cách xử lý khi hết hạn, mục đích trích xuất."""
    return request.app.state.datagov.catalog()


@router.get("/data/retention")
def retention_status(request: Request, p: Principal = Depends(require(Perm.DATA_MANAGE, Perm.AUDIT_READ))) -> dict:
    """Số bản ghi, bản ghi cũ nhất, số đến hạn của từng kho."""
    return request.app.state.datagov.status()


@router.get("/data/backup")
def backup_status(request: Request, p: Principal = Depends(require(Perm.DATA_MANAGE, Perm.AUDIT_READ))) -> dict:
    """Tình trạng sao lưu (Mục 8.2): lưu trữ WAL liên tục, bản sao CSDL và kho gói hồ sơ ở kho cục bộ và kho ngoài nơi đặt hệ
    thống, lần diễn tập khôi phục gần nhất; các vấn đề đang có (cũng phát cảnh báo BACKUP)."""
    return request.app.state.backup.state()


class RetentionRunIn(BaseModel):
    dry_run: bool = Field(default=True, description="true: chỉ đếm; false: xoá dữ liệu quá hạn (không hoàn tác)")


@router.post("/data/retention/run")
def retention_run(body: RetentionRunIn, request: Request, p: Principal = Depends(require(Perm.DATA_MANAGE))) -> dict:
    """Áp thời hạn lưu. Nhóm chưa chốt hạn bỏ qua; gói hồ sơ, báo cáo, nhật ký kiểm toán không bị xoá."""
    return request.app.state.datagov.run(p.actor(), dry_run=body.dry_run)


@router.get("/records/{record_id}/export", response_class=Response,
            responses={200: {"content": {"application/zip": {}}, "description": "ZIP trích xuất, manifest ghi gói gốc và cách làm mờ"}})
def export_record(record_id: uuid.UUID, request: Request, purpose: Purpose = Query(description="Mục đích trích xuất"),
                  profile: Literal["auto", "full", "redacted"] = "auto", note: str | None = Query(default=None, max_length=300),
                  p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> Response:
    """Trích xuất gói cho một mục đích. `auto`: bản đầy đủ nếu có quyền đọc dữ liệu cá nhân, không thì bản làm mờ.
    Header X-Export-SHA256 và X-Export-Signature (JWS của B1). Mỗi lần trích xuất, kể cả bị từ chối, được ghi nhật ký."""
    try:
        out, body = request.app.state.datagov.export(p.actor(), record_id, purpose=purpose, profile=profile,
                                                     personal_ok=has(p, Perm.PERSONAL_DATA_READ), note=note)
    except RecordError as e:
        raise HTTPException(e.status, e.detail)
    name = f"B1-{out['flight_id'][:8]}-v{out['version']}-{out['profile']}-{out['export_id'][:8]}.zip"
    return Response(body, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "X-Export-SHA256": out["sha256"],
                             "X-Export-Signature": out["signature"], "X-Export-Profile": out["profile"],
                             "X-Record-SHA256": request.app.state.records.get(record_id)["sha256"]})
