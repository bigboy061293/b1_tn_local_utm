"""API USS của B1 cho USS khác (ASTM F3548-21 `utm.yaml`, phần `/uss/v1`). Chỉ nhận token khi `B1_USS_ENABLED` và có khoá kiểm
token hệ sinh thái; chưa bật thì mọi lời gọi bị từ chối 401."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response

from b1.uss.auth import UssCaller, require_scope

SC, CMSA = "utm.strategic_coordination", "utm.conformance_monitoring_sa"
ANY_SCOPE = (SC, CMSA, "utm.constraint_management", "utm.constraint_processing", "utm.availability_arbitration")

router = APIRouter(prefix="/uss/v1", tags=["USS (F3548)"])


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/operational_intents/{entityid}")
def get_operational_intent(entityid: uuid.UUID, request: Request, caller: UssCaller = Depends(require_scope(SC))) -> dict:
    """Chi tiết ý định bay của B1 (GetOperationalIntentDetailsResponse)."""
    oi = request.app.state.uss.published(entityid)
    if oi is None:
        raise HTTPException(404, "không có ý định bay")
    return {"operational_intent": oi}


@router.get("/operational_intents/{entityid}/telemetry")
def get_operational_intent_telemetry(entityid: uuid.UUID, request: Request,
                                     caller: UssCaller = Depends(require_scope(CMSA))) -> dict:
    """Vị trí tàu bay khi ý định đang Nonconforming hoặc Contingent (GetOperationalIntentTelemetryResponse)."""
    status, body = request.app.state.uss.telemetry(entityid)
    if status == "missing":
        raise HTTPException(404, "không có ý định bay")
    if status == "nominal":
        raise HTTPException(409, "ý định bay đang theo kế hoạch, không cung cấp telemetry")
    if status == "none":
        raise HTTPException(412, "chưa có telemetry")
    return body


@router.post("/operational_intents", status_code=204, response_class=Response)
def notify_operational_intent(request: Request, body: dict = Body(...), caller: UssCaller = Depends(require_scope(SC))) -> Response:
    """USS khác báo ý định của họ đổi hoặc bị xoá (PutOperationalIntentDetailsParameters)."""
    if not isinstance(body.get("operational_intent_id"), str) or not isinstance(body.get("subscriptions"), list):
        raise HTTPException(400, "thiếu operational_intent_id hoặc subscriptions")
    oi = body.get("operational_intent")
    if oi is not None and not (isinstance(oi, dict) and isinstance(oi.get("reference"), dict) and oi["reference"].get("ovn")):
        raise HTTPException(400, "operational_intent phải có reference.ovn")
    try:
        request.app.state.uss.on_notification(body)
    except (KeyError, TypeError, ValueError) as e:
        raise HTTPException(400, f"thông báo không hợp lệ: {e}")
    return Response(status_code=204)


@router.post("/constraints", status_code=204, response_class=Response)
def notify_constraint(request: Request, body: dict = Body(...), caller: UssCaller = Depends(require_scope(*ANY_SCOPE))) -> Response:
    """B1 không đăng ký nhận ràng buộc (notify_for_constraints=false); nhận cho đúng giao diện rồi bỏ qua."""
    return Response(status_code=204)


@router.post("/reports", status_code=201)
def make_report(request: Request, body: dict = Body(...), caller: UssCaller = Depends(require_scope(*ANY_SCOPE))) -> dict:
    """USS khác báo lỗi trao đổi với B1 (ErrorReport). Ghi nhật ký truy vết để đội vận hành xem."""
    rid = str(uuid.uuid4())
    request.app.state.audit.record(caller.actor(_ip(request)), "uss.report.receive", target_type="uss_report", target_id=rid,
                                   detail={"exchange": body.get("exchange")})
    return {**body, "report_id": rid}
