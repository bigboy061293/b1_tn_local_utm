"""API USS của B1 cho USS khác (ASTM F3548-21 `utm.yaml`, phần `/uss/v1`). Chỉ nhận token khi `B1_USS_ENABLED` và có khoá kiểm
token hệ sinh thái; chưa bật thì mọi lời gọi bị từ chối 401."""
from __future__ import annotations

import datetime as dt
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


# ---------- giao diện kiểm thử InterUSS flight_planning/v1 ----------

FP_PLAN, FP_DIRECT = "interuss.flight_planning.plan", "interuss.flight_planning.direct_automated_test"
fp_router = APIRouter(prefix="/flight_planning/v1", tags=["Kiểm thử InterUSS"])


def _tester(request: Request):
    t = getattr(request.app.state, "uss_tester", None)
    if t is None or not request.app.state.settings.uss_test_interface:
        raise HTTPException(404, "giao diện kiểm thử chưa bật")
    return t


@fp_router.get("/status")
def fp_status(request: Request, caller: UssCaller = Depends(require_scope(FP_DIRECT))) -> dict:
    from b1.uss.testing import API_NAME, API_VERSION
    _tester(request)
    return {"status": "Ready", "api_name": API_NAME, "api_version": API_VERSION}


@fp_router.put("/flight_plans/{flight_plan_id}")
def fp_upsert(flight_plan_id: uuid.UUID, request: Request, body: dict = Body(...),
              caller: UssCaller = Depends(require_scope(FP_PLAN))) -> dict:
    t = _tester(request)
    if not isinstance(body.get("flight_plan"), dict) or "basic_information" not in body["flight_plan"]:
        raise HTTPException(400, "thiếu flight_plan.basic_information")
    return t.upsert(flight_plan_id, body)


@fp_router.delete("/flight_plans/{flight_plan_id}")
def fp_delete(flight_plan_id: uuid.UUID, request: Request, caller: UssCaller = Depends(require_scope(FP_PLAN))) -> dict:
    return _tester(request).delete(flight_plan_id)


@fp_router.post("/clear_area_requests")
def fp_clear_area(request: Request, body: dict = Body(...), caller: UssCaller = Depends(require_scope(FP_DIRECT))) -> dict:
    t = _tester(request)
    if not isinstance(body.get("extent"), dict):
        raise HTTPException(400, "thiếu extent")
    return t.clear_area(body["extent"])


@fp_router.get("/user_notifications")
def fp_user_notifications(request: Request, after: str, before: str | None = None,
                          caller: UssCaller = Depends(require_scope(FP_PLAN))) -> dict:
    """Thông báo xung đột người dùng thấy trong khoảng [after, before] (SCD0090, SCD0095); thiếu `before` là tới hiện tại."""
    _tester(request)
    try:
        t0 = dt.datetime.fromisoformat(after.replace("Z", "+00:00"))
        t1 = dt.datetime.fromisoformat(before.replace("Z", "+00:00")) if before else dt.datetime.now(dt.timezone.utc)
    except ValueError:
        raise HTTPException(400, "after, before phải là thời điểm RFC3339")
    out = [{"observed_at": {"value": n["observed_at"].isoformat().replace("+00:00", "Z"), "format": "RFC3339"},
            "conflicts": n["conflicts"]} for n in list(request.app.state.uss.user_notifications) if t0 <= n["observed_at"] <= t1]
    return {"user_notifications": out}


# ---------- giao diện phiên bản InterUSS (versioning) ----------

ver_router = APIRouter(prefix="/versioning", tags=["Kiểm thử InterUSS"])


@ver_router.get("/versions/{system_identity}")
def get_version(system_identity: str, request: Request,
                caller: UssCaller = Depends(require_scope("interuss.versioning.read_system_versions"))) -> dict:
    """Phiên bản B1 đang chạy (GEN0305: USS báo được phiên bản hệ thống trong môi trường thử)."""
    return {"system_identity": system_identity, "system_version": request.app.version}
