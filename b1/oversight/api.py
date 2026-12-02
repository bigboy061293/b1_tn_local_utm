"""I-03: API chỉ đọc cho tỉnh và cơ quan quản lý (Bộ Quốc phòng, Bộ Công an, Ban công tác liên ngành, Bộ phận điều phối bay
tầm thấp, Kiểm toán). Chỉ có GET; mọi lần đọc dùng chung xác thực OAuth 2.0 của B1 (tài khoản người hoặc tài khoản máy)."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from b1.auth import Principal, require
from b1.identity.roles import Perm

router = APIRouter(prefix="/oversight/v1", tags=["I-03 Chỉ đọc cho cơ quan quản lý"])
READ = require(Perm.OVERSIGHT_READ)


@router.get("/snapshot")
def snapshot(request: Request, p: Principal = Depends(READ)) -> dict:
    """Chuyến đã cho phép cất cánh hoặc đang bay: vị trí, vận tốc, quỹ đạo dự kiến; trạng thái từng khối."""
    return request.app.state.oversight.snapshot()


@router.get("/snapshot.geojson", responses={200: {"content": {"application/geo+json": {}}}})
def snapshot_geojson(request: Request, p: Principal = Depends(READ)) -> dict:
    """Như /snapshot, dạng GeoJSON: khối (Polygon), chuyến (Point có độ cao), quỹ đạo dự đoán 60 giây (LineString)."""
    return request.app.state.oversight.geojson()


@router.get("/blocks")
def blocks(request: Request, p: Principal = Depends(READ)) -> dict:
    """Trạng thái khối: đang kích hoạt hay không, đợt kích hoạt hiện tại và sắp tới, tầng độ cao kèm hệ quy chiếu."""
    return {"items": request.app.state.oversight.blocks()}


@router.get("/flights")
def flights(request: Request, start: dt.datetime | None = Query(default=None, alias="from", description="RFC 3339; mặc định bây giờ"),
            end: dt.datetime | None = Query(default=None, alias="to", description="RFC 3339; mặc định +7 ngày"),
            p: Principal = Depends(READ)) -> dict:
    """Danh sách chuyến đã xếp lịch (và đã cho phép, đang bay, đã hạ cánh) có khung giờ giao khoảng [from, to), tối đa 31 ngày."""
    now = dt.datetime.now(dt.timezone.utc)
    start = start or now
    end = end or start + dt.timedelta(days=7)
    if start.tzinfo is None or end.tzinfo is None:
        raise HTTPException(400, "thời gian phải có múi giờ (RFC 3339)")
    if end <= start or end - start > dt.timedelta(days=31):
        raise HTTPException(400, "khoảng thời gian phải dương và không quá 31 ngày")
    return {"from": start.isoformat(), "to": end.isoformat(), "items": request.app.state.oversight.flights(start, end)}
