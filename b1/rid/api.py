"""API Network Remote ID của B1 (ASTM F3411-22a, phần bên cung cấp `/rid/v2/uss`) và giao diện nạp chuyến thử của InterUSS
(`/rid/injection`, chỉ môi trường thử). Xác thực bằng token hệ sinh thái như API USS F3548; chưa bật USS thì từ chối 401."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request

from b1.rid.service import RidError
from b1.uss.auth import UssCaller, require_scope

SCOPE_DP, SCOPE_INJECT = "rid.display_provider", "rid.inject_test_data"

router = APIRouter(prefix="/rid/v2/uss", tags=["Network Remote ID (F3411)"])


def _err(e: RidError) -> HTTPException:
    return HTTPException(e.status, e.detail)


@router.get("/flights")
def search_flights(request: Request, view: str = Query(..., description="lat1,lng1,lat2,lng2"),
                   recent_positions_duration: float = Query(0.0), caller: UssCaller = Depends(require_scope(SCOPE_DP))) -> dict:
    """Chuyến B1 trong khung nhìn (GetFlightsResponse). Đường chéo khung nhìn tối đa 7 km."""
    try:
        return request.app.state.rid.flights(view, recent_positions_duration)
    except RidError as e:
        raise _err(e)


@router.get("/flights/{flight_id}/details")
def flight_details(flight_id: str, request: Request, caller: UssCaller = Depends(require_scope(SCOPE_DP))) -> dict:
    """Định danh của một chuyến (GetFlightDetailsResponse)."""
    out = request.app.state.rid.flight_details(flight_id)
    if out is None:
        raise HTTPException(404, "không có chuyến")
    return out


# ---------- giao diện nạp chuyến thử InterUSS (rid/v1 injection) ----------

inj_router = APIRouter(prefix="/rid/injection", tags=["Kiểm thử InterUSS"])


def _rid_test(request: Request):
    if not request.app.state.settings.uss_test_interface:
        raise HTTPException(404, "giao diện kiểm thử chưa bật")
    return request.app.state.rid


@inj_router.put("/tests/{test_id}")
def create_test(test_id: str, request: Request, body: dict = Body(...), caller: UssCaller = Depends(require_scope(SCOPE_INJECT))) -> dict:
    try:
        _code, out = _rid_test(request).create_test(test_id, body)
    except RidError as e:
        raise _err(e)
    return out


@inj_router.delete("/tests/{test_id}/{version}")
def delete_test(test_id: str, version: str, request: Request, caller: UssCaller = Depends(require_scope(SCOPE_INJECT))) -> dict:
    try:
        return _rid_test(request).delete_test(test_id, version)
    except RidError as e:
        raise _err(e)


@inj_router.get("/user_notifications")
def user_notifications(request: Request, after: str, before: str | None = None,
                       caller: UssCaller = Depends(require_scope(SCOPE_INJECT))) -> dict:
    """Thông báo B1 đã gửi người điều khiển (NET0030, NET0040) trong khoảng [after, before]; thiếu `before` là tới hiện tại."""
    rid = _rid_test(request)
    try:
        t0 = dt.datetime.fromisoformat(after.replace("Z", "+00:00"))
        t1 = dt.datetime.fromisoformat(before.replace("Z", "+00:00")) if before else None
    except ValueError:
        raise HTTPException(400, "after, before phải là thời điểm RFC3339")
    if t1 is not None and t1 < t0:
        raise HTTPException(400, "before sớm hơn after")
    return {"user_notifications": rid.notifications(t0, t1)}
