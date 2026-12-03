"""I-06 Dữ liệu trạm RIS (hợp đồng api/i06-ris-station.openapi.yaml) và đọc vết, trạng thái trạm, đối chiếu Remote ID.

Trạm là tài khoản máy có vai trò `ris_station`; token mang claim `station_id` của đúng trạm (cấu hình ở bên cấp danh tính),
chứng chỉ thiết bị kiểm ở cổng vào (mTLS).
"""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from b1.auth import Principal, require
from b1.identity.roles import Perm
from b1.surveillance.service import STATIONS, SurveillanceService

router = APIRouter(prefix="/ris/v1", tags=["I-06 Trạm RIS"])
ops_router = APIRouter(prefix="/v1/surveillance", tags=["Giám sát"])


def svc(request: Request) -> SurveillanceService:
    return request.app.state.surveillance


@router.get("/stations/{station_id}/policy")
def station_policy(station_id: Literal[STATIONS], request: Request,  # type: ignore[valid-type]
                   p: Principal = Depends(require(Perm.STATION_SUBMIT))) -> dict:
    """Chính sách cắt giảm hiện hành của trạm (Mục 8.4). Trạm đọc định kỳ, áp, báo lại `policyVersion` trong bản ghi trạng thái."""
    if p.claims.get("station_id") != station_id:
        raise HTTPException(403, "token không thuộc trạm này")
    return request.app.state.degradation.policy(station_id)


@ops_router.get("/degradation")
def degradation(request: Request, p: Principal = Depends(require(Perm.AIRSPACE_READ))) -> dict:
    """Mức suy giảm từng trạm và cả hành lang, chính sách cắt giảm và trạm đã áp chưa, khối đang khoá xếp lịch do mất trạm."""
    return request.app.state.degradation.state()


@router.post("/stations/{station_id}/records", status_code=202)
def post_records(station_id: Literal[STATIONS], request: Request, body: dict = Body(...),  # type: ignore[valid-type]
                 p: Principal = Depends(require(Perm.STATION_SUBMIT))) -> JSONResponse:
    if p.claims.get("station_id") != station_id:
        request.app.state.audit.record(p.actor(), "ris.records.submit", "denied", target_type="station", target_id=station_id,
                                       detail={"reason": "token không thuộc trạm này"})
        raise HTTPException(403, "token không thuộc trạm này")
    recs = body.get("records") if isinstance(body, dict) else None
    if not isinstance(recs, list) or not 1 <= len(recs) <= 1000:
        raise HTTPException(400, "thân yêu cầu phải là {\"records\": [...]} với 1–1000 bản ghi")
    ack = svc(request).ingest(station_id, recs, backfill=bool(body.get("backfill")))
    ack.pop("alerts", None)
    return JSONResponse(ack, status_code=202)


@ops_router.get("/tracks")
def tracks(request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    """Vết ADS-B đã gộp và vết Broadcast Remote ID. `status: degraded` khi quá 15 giây, kèm vòng bất định."""
    return svc(request).tracks()


@ops_router.get("/stations")
def stations(request: Request, p: Principal = Depends(require(Perm.AIRSPACE_READ))) -> dict:
    """Trạng thái 5 trạm và mức suy giảm (L0, L1 4G/5G, L2 mất trạm, L4 bộ lưu điện), thời tiết đo gần nhất."""
    return {"items": svc(request).stations()}


@ops_router.get("/stations/{station_id}/quality")
def station_quality(station_id: Literal[STATIONS], request: Request,  # type: ignore[valid-type]
                    since: dt.datetime | None = Query(default=None, description="Mặc định 10 phút trước"),
                    until: dt.datetime | None = Query(default=None, description="Mặc định bây giờ"),
                    p: Principal = Depends(require(Perm.AIRSPACE_READ))) -> dict:
    """Chất lượng dữ liệu một trạm: độ trễ trạm → B1 và nguồn → trạm theo luồng (p50, p95, p99, lớn nhất), khoảng trống lớn
    nhất, tần suất Remote ID từng UAS ID, trạng thái đồng hồ PTP. Dùng khi thử thực địa và chẩn đoán trạm. Tối đa 24 giờ."""
    now = dt.datetime.now(dt.timezone.utc)
    until = until or now
    since = since or until - dt.timedelta(minutes=10)
    if since.tzinfo is None or until.tzinfo is None:
        raise HTTPException(422, "since, until phải có múi giờ")
    if not dt.timedelta(0) < until - since <= dt.timedelta(hours=24):
        raise HTTPException(422, "khoảng thời gian phải dương và không quá 24 giờ")
    return svc(request).quality(station_id, since, until)


@ops_router.get("/centerline")
def centerline(request: Request, p: Principal = Depends(require(Perm.AIRSPACE_READ))) -> dict:
    """Tim tuyến dùng cho giám sát lệch tuyến, kèm ngưỡng vùng bình thường và vùng dự phòng (D6)."""
    st = request.app.state.settings
    return {"type": "Feature", "geometry": {"type": "LineString", "coordinates": request.app.state.monitor.centerline.pts},
            "properties": {"normal_half_width_m": st.normal_half_width_m, "contingency_half_width_m": st.contingency_half_width_m}}


@ops_router.get("/flights/{flight_id}/rid-reconciliation")
def reconciliation(flight_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    """Tỷ lệ đối chiếu Broadcast Remote ID với telemetry của chuyến (AT-05)."""
    r = svc(request).reconciliation(flight_id)
    if r is None:
        raise HTTPException(404, "chưa có bản tin Remote ID nào của chuyến này")
    return r
