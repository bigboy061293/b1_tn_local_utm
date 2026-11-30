"""Thang dừng 3 cấp (F-07), nhiệm vụ an ninh – quốc phòng (F-08), lệnh tới phương tiện, báo cáo sự cố (F-09)."""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator

from b1.auth import Principal, require
from b1.control.commands import CommandError
from b1.control.service import ControlError
from b1.identity.roles import Perm, Role
from b1.incidents.service import IncidentError

router = APIRouter(prefix="/v1", tags=["Thang dừng, nhiệm vụ, sự cố"])
# Kênh lệnh xuống của I-07 (khách hàng): hỏi vòng và xác nhận.
i07_router = APIRouter(prefix="/telemetry/v1", tags=["I-07 Telemetry"])

Action = Literal["HOLD", "RTL", "LAND"]


def _err(e: Exception) -> HTTPException:
    return HTTPException(e.status, e.detail)


def require_duty(request: Request, p: Principal, action: str) -> None:
    """Trưởng bộ phận chỉ ra lệnh dừng khi đang trực (Đặc tả Mục 1.1); Cán bộ an toàn bay trực ban thì luôn được."""
    st = request.app.state
    now = dt.datetime.now(dt.timezone.utc)
    holders = [r for r in (Role.DUTY_SAFETY_OFFICER, Role.CORRIDOR_HEAD) if r in p.roles]
    need = st.settings.duty_required_roles
    if not any(r.value not in need or st.operations.on_duty(p.user_id, r.value, now) for r in holders):
        st.audit.record(p.actor(), action, "rejected", detail={"reason": "chưa vào ca trực"})
        raise HTTPException(409, f"vai trò {', '.join(r.value for r in holders)} phải có ca trực đang hiệu lực")


def _label(p: Principal) -> str:
    return f"{p.display_name} ({', '.join(sorted(r.value for r in p.roles))})"


# ---------- thang dừng ----------

class StopIn(BaseModel):
    level: Literal[1, 2, 3] = Field(description="1 dừng thiết bị, 2 dừng khối, 3 dừng toàn hành lang")
    action: Action = Field(default="LAND", description="Phương tiện đang bay phải: HOLD dừng tại chỗ, RTL quay về, LAND hạ cánh")
    reason: str = Field(min_length=3, max_length=500)
    flight_id: uuid.UUID | None = None
    block_id: str | None = None

    @model_validator(mode="after")
    def _scope(self):
        if self.level == 1 and not self.flight_id:
            raise ValueError("dừng thiết bị cần flight_id")
        if self.level == 2 and not self.block_id:
            raise ValueError("dừng khối cần block_id")
        return self


class Confirmation(BaseModel):
    reference: str = Field(min_length=2, max_length=200, description="Số văn bản xác nhận của Ban công tác liên ngành")
    confirmed_by: str = Field(min_length=2, max_length=200, description="Người, đơn vị xác nhận")
    confirmed_at: dt.datetime | None = None
    note: str | None = Field(default=None, max_length=1000)


@router.post("/stops", status_code=201)
def issue_stop(body: StopIn, request: Request, p: Principal = Depends(require(Perm.STOP_ISSUE))) -> dict:
    """Ra lệnh dừng. Chỉ Cán bộ an toàn bay trực ban và Trưởng bộ phận (khi trực), có xác thực đa yếu tố, ghi nhật ký."""
    require_duty(request, p, "control.stop.issue")
    try:
        return request.app.state.control.issue_stop(p.actor(), level=body.level, action=body.action, reason=body.reason,
                                                    flight_id=body.flight_id, block_id=body.block_id, label=_label(p))
    except (ControlError, CommandError) as e:
        raise _err(e)


@router.get("/stops")
def list_stops(request: Request, active: bool = False, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    return {"items": request.app.state.control.stops(active_only=active)}


@router.get("/stops/{stop_id}")
def get_stop(stop_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    x = request.app.state.control.stop(stop_id)
    if x is None:
        raise HTTPException(404, "không có lệnh dừng")
    return {**x, "commands": request.app.state.commands.list(stop_order_id=stop_id)}


@router.post("/stops/{stop_id}/lift")
def lift_stop(stop_id: uuid.UUID, body: Confirmation, request: Request, p: Principal = Depends(require(Perm.STOP_ISSUE))) -> dict:
    """Mở lại khối, hành lang khi Ban công tác liên ngành đã xác nhận (ghi số văn bản). Chuyến bị rút cho phép phải cho phép lại."""
    require_duty(request, p, "control.stop.lift")
    try:
        return request.app.state.control.lift_stop(p.actor(), stop_id, body.model_dump())
    except ControlError as e:
        raise _err(e)


# ---------- nhiệm vụ an ninh – quốc phòng ----------

class MissionIn(BaseModel):
    request_reference: str = Field(min_length=2, max_length=200, description="Số văn bản yêu cầu của cơ quan có thẩm quyền")
    requesting_agency: str = Field(min_length=2, max_length=200)
    block_ids: list[str] | None = Field(default=None, description="Để trống: toàn hành lang")
    starts_at: dt.datetime | None = Field(default=None, description="Để trống: ngay bây giờ")
    ends_at: dt.datetime
    note: str | None = Field(default=None, max_length=1000)


@router.post("/missions", status_code=201)
def activate_mission(body: MissionIn, request: Request, p: Principal = Depends(require(Perm.MISSION_MANAGE))) -> dict:
    """Kích hoạt chế độ phục vụ nhiệm vụ: huỷ lịch trong vùng và khung giờ, lệnh hạ cánh cho mọi chuyến đang bay trong vùng,
    chặn xếp lịch mới. Bộ Quốc phòng, Bộ Công an chỉ đọc trên B1: Trưởng bộ phận kích hoạt theo văn bản yêu cầu."""
    require_duty(request, p, "control.mission.activate")
    start = body.starts_at or dt.datetime.now(dt.timezone.utc)
    if start.tzinfo is None or body.ends_at.tzinfo is None:
        raise HTTPException(422, "giờ phải có múi giờ (RFC 3339)")
    try:
        return request.app.state.control.activate_mission(p.actor(), request_reference=body.request_reference,
                                                          requesting_agency=body.requesting_agency, block_ids=body.block_ids,
                                                          starts_at=start, ends_at=body.ends_at, note=body.note)
    except (ControlError, CommandError) as e:
        raise _err(e)


@router.get("/missions")
def list_missions(request: Request, active: bool = False, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    return {"items": request.app.state.control.missions(active_only=active)}


@router.get("/missions/{mission_id}")
def get_mission(mission_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    m = request.app.state.control.mission(mission_id)
    if m is None:
        raise HTTPException(404, "không có nhiệm vụ")
    return m


@router.post("/missions/{mission_id}/end")
def end_mission(mission_id: uuid.UUID, body: Confirmation, request: Request,
                p: Principal = Depends(require(Perm.MISSION_MANAGE))) -> dict:
    require_duty(request, p, "control.mission.end")
    try:
        return request.app.state.control.end_mission(p.actor(), mission_id, body.model_dump())
    except ControlError as e:
        raise _err(e)


# ---------- lệnh (vận hành đọc) ----------

@router.get("/commands")
def list_commands(request: Request, flight_id: uuid.UUID | None = None, open: bool = False,
                  p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    return {"items": request.app.state.commands.list(flight_id=flight_id, open_only=open, limit=200)}


@router.get("/commands/{command_id}")
def get_command(command_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    c = request.app.state.commands.get(command_id)
    if c is None:
        raise HTTPException(404, "không có lệnh")
    return c


# ---------- báo cáo sự cố ----------

class IncidentIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    severity: Literal["warning", "critical"] = "critical"
    flight_ids: list[uuid.UUID] = Field(default_factory=list)
    started_at: dt.datetime | None = None


class SignIn(BaseModel):
    narrative: str = Field(min_length=10, max_length=10000, description="Diễn biến, nguyên nhân sơ bộ, biện pháp đã làm")
    confirm: Literal[True]


@router.get("/incidents")
def list_incidents(request: Request, state: Literal["draft", "submitted"] | None = None,
                   p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    return {"items": request.app.state.incidents.list(state=state)}


@router.get("/incidents/{incident_id}")
def get_incident(incident_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL))) -> dict:
    try:
        return request.app.state.incidents.get(incident_id)
    except IncidentError as e:
        raise _err(e)


@router.post("/incidents", status_code=201)
def open_incident(body: IncidentIn, request: Request, p: Principal = Depends(require(Perm.STOP_ISSUE))) -> dict:
    """Người trực ghi một sự cố B1 chưa tự phát hiện. B1 lập bản nháp ngay."""
    return request.app.state.incidents.open("manual", body.severity, body.title,
                                            started_at=body.started_at or dt.datetime.now(dt.timezone.utc),
                                            flight_ids=[str(f) for f in body.flight_ids], links={}, actor=p.actor())


@router.post("/incidents/{incident_id}/sign")
def sign_incident(incident_id: uuid.UUID, body: SignIn, request: Request, p: Principal = Depends(require(Perm.STOP_ISSUE))) -> dict:
    """Ký báo cáo sự cố: phải đăng nhập lại trong 10 phút (như ký cho phép cất cánh). Hạn ký: 10 phút từ khi xảy ra."""
    st = request.app.state
    auth_time = p.claims.get("auth_time")
    now = dt.datetime.now(dt.timezone.utc).timestamp()
    if not (isinstance(auth_time, (int, float)) and now - auth_time <= st.settings.signature_max_auth_age_s):
        st.audit.record(p.actor(), "incident.sign", "rejected", target_type="incident", target_id=incident_id,
                        detail={"reason": "chưa đăng nhập lại"})
        raise HTTPException(409, f"phải đăng nhập lại (claim auth_time) trong {st.settings.signature_max_auth_age_s // 60} phút "
                                 "trước khi ký")
    signer = {"user_id": str(p.user_id), "subject": p.subject, "display_name": p.display_name,
              "roles": sorted(r.value for r in p.roles), "amr": p.claims.get("amr"), "auth_time": auth_time,
              "issuer": p.claims.get("iss")}
    try:
        return st.incidents.sign(p.actor(), incident_id, body.narrative, signer)
    except IncidentError as e:
        raise _err(e)


# ---------- I-07: lệnh xuống cho trạm điều khiển của khách ----------

def _own_flight(request: Request, p: Principal, flight_id: uuid.UUID) -> None:
    from b1.telemetry.api import SCOPE, customer_of
    st = request.app.state
    if st.settings.telemetry_require_scope and SCOPE not in str(p.claims.get("scope", "")).split():
        raise HTTPException(403, f"token thiếu phạm vi quyền {SCOPE}")
    t = st.telemetry.target(flight_id)
    if t is None or t.customer_id != customer_of(request, p):
        raise HTTPException(404, "không có chuyến bay")


class AckIn(BaseModel):
    result: Literal["accepted", "rejected"]
    detail: str | None = Field(default=None, max_length=300)


@i07_router.get("/flights/{flight_id}/commands")
def poll_commands(flight_id: uuid.UUID, request: Request, after: int = 0, wait: float = Query(default=0, ge=0, le=25),
                  p: Principal = Depends(require(Perm.REQUEST_OWN))) -> dict:
    """Lệnh đang mở cho chuyến (seq > after). `wait` > 0: chờ tới khi có lệnh hoặc hết giờ (hỏi vòng dài).

    Mỗi lệnh có chữ ký JWS ES256 của B1 (`signature`), kiểm bằng khoá ở /v1/signing-keys. Trạm điều khiển phải xác nhận
    trong 5 giây và cho phương tiện thi hành; B1 kiểm thi hành qua telemetry."""
    _own_flight(request, p, flight_id)
    return {"items": request.app.state.commands.poll(flight_id, after, wait)}


@i07_router.post("/flights/{flight_id}/commands/{command_id}/ack")
def ack_command(flight_id: uuid.UUID, command_id: uuid.UUID, body: AckIn, request: Request,
                p: Principal = Depends(require(Perm.REQUEST_OWN))) -> dict:
    _own_flight(request, p, flight_id)
    try:
        c = request.app.state.commands.ack(command_id, "https", body.result, body.detail, flight_id=flight_id)
    except CommandError as e:
        raise _err(e)
    return {"commandId": c["id"], "state": c["state"], "ackedAt": c["acked_at"]}
