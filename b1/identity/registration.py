"""Đăng ký tài khoản B1 (F-12).

Một người đã có danh tính ở bên cấp danh tính (đăng nhập được) nhưng chưa có tài khoản B1 thì gửi yêu cầu: họ tên, đơn vị,
vai trò xin, lý do. Kỹ sư công nghệ thông tin (quyền `user.manage`, có MFA) duyệt và chọn vai trò thật sự cấp, hoặc từ chối
kèm lý do. Người dùng không bao giờ tự cấp vai trò; tài khoản máy (cổng tỉnh, trạm RIS) không đăng ký qua đây.
Mọi bước ghi nhật ký truy vết.
"""
from __future__ import annotations

import datetime as dt
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from b1.audit.service import Actor
from b1.auth import Principal, require, verified_claims
from b1.db import get_session
from b1.identity.models import Organization, RegistrationRequest, RoleAssignment, UserAccount
from b1.identity.roles import Perm, Role

router = APIRouter(prefix="/v1", tags=["Danh tính"])

MACHINE_ROLES = frozenset({Role.PROVINCE_PORTAL, Role.RIS_STATION})
CUSTOMER_ROLES = frozenset({Role.CUSTOMER_OPERATOR, Role.CUSTOMER_TRAINING})
MAX_REQUESTS_PER_IDENTITY = 10  # chặn gửi tràn; quá số này thì liên hệ kỹ sư CNTT


class RegistrationIn(BaseModel):
    display_name: str = Field(min_length=2, max_length=200)
    email: str | None = Field(default=None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    phone: str | None = Field(default=None, max_length=30, pattern=r"^\+?[0-9 .-]{6,30}$")
    org_id: uuid.UUID | None = Field(default=None, description="Đơn vị đã có trong B1")
    org_note: str | None = Field(default=None, max_length=200, description="Tên đơn vị khi chưa có trong B1")
    requested_roles: list[Role] = Field(min_length=1, max_length=4)
    reason: str = Field(min_length=10, max_length=2000, description="Công việc cần làm trên B1")


class ApproveIn(BaseModel):
    roles: list[Role] = Field(min_length=1, max_length=6, description="Vai trò cấp; có thể khác vai trò xin")
    org_id: uuid.UUID | None = Field(default=None, description="Bỏ trống thì dùng đơn vị trong yêu cầu")
    expires_at: dt.datetime | None = Field(default=None, description="Bắt buộc với tài khoản khách hàng (hết hạn theo đợt thử)")
    display_name: str | None = Field(default=None, min_length=2, max_length=200)
    note: str | None = Field(default=None, max_length=2000)


class RejectIn(BaseModel):
    note: str = Field(min_length=5, max_length=2000, description="Lý do từ chối, người đăng ký đọc được")


def _out(r: RegistrationRequest) -> dict:
    return {"id": str(r.id), "issuer": r.issuer, "subject": r.subject, "display_name": r.display_name, "email": r.email,
            "phone": r.phone, "org_id": r.org_id and str(r.org_id), "org_note": r.org_note,
            "requested_roles": r.requested_roles, "reason": r.reason, "status": r.status, "mfa_at_request": r.mfa_at_request,
            "created_at": r.created_at, "decided_at": r.decided_at, "decided_by": r.decided_by and str(r.decided_by),
            "decision_note": r.decision_note, "user_id": r.user_id and str(r.user_id)}


def _mine_out(r: RegistrationRequest) -> dict:
    """Người đăng ký chỉ thấy yêu cầu của mình, không thấy ai duyệt."""
    out = _out(r)
    out.pop("decided_by")
    return out


def _check_roles(roles: list[Role]) -> None:
    bad = sorted(r.value for r in roles if r in MACHINE_ROLES)
    if bad:
        raise HTTPException(422, f"tài khoản máy ({', '.join(bad)}) do kỹ sư CNTT tạo trực tiếp, không đăng ký")


def _requester(request: Request, claims: dict) -> Actor:
    return Actor(None, str(claims["sub"]), (), request.client.host if request.client else None)


def _mfa(request: Request, claims: dict) -> bool:
    return any(m in request.app.state.settings.mfa_amr_values for m in (claims.get("amr") or []))


# ---------- người đăng ký ----------

def unregistered_claims(request: Request, claims: dict = Depends(verified_claims)) -> dict:
    """Token hợp lệ của một danh tính chưa có tài khoản B1. Người đã có tài khoản (kể cả tài khoản chỉ đọc) bị từ chối 403
    trước khi đọc thân yêu cầu: đổi vai trò đi qua kỹ sư CNTT, không qua đăng ký."""
    with request.app.state.sessionmaker() as s:
        if s.scalar(select(UserAccount.id).where(UserAccount.issuer == str(claims["iss"]),
                                                 UserAccount.subject == str(claims["sub"]))):
            request.app.state.audit.record(_requester(request, claims), "identity.registration.submit", "denied",
                                           detail={"reason": "đã có tài khoản B1", "path": request.url.path})
            raise HTTPException(403, "danh tính này đã có tài khoản B1; đổi vai trò liên hệ kỹ sư công nghệ thông tin")
    return claims


@router.post("/registrations", status_code=201)
def submit(body: RegistrationIn, request: Request, claims: dict = Depends(unregistered_claims),
           s: Session = Depends(get_session)) -> dict:
    """Gửi yêu cầu cấp tài khoản. Cần token hợp lệ của bên cấp danh tính; chưa cần tài khoản B1."""
    iss, sub = str(claims["iss"]), str(claims["sub"])
    _check_roles(body.requested_roles)
    if body.org_id is not None and s.get(Organization, body.org_id) is None:
        raise HTTPException(422, "không có đơn vị này")
    n = s.scalar(select(func.count()).select_from(RegistrationRequest).where(
        RegistrationRequest.issuer == iss, RegistrationRequest.subject == sub))
    if n >= MAX_REQUESTS_PER_IDENTITY:
        raise HTTPException(429, "đã gửi quá nhiều yêu cầu, liên hệ kỹ sư công nghệ thông tin")
    r = RegistrationRequest(issuer=iss, subject=sub, display_name=body.display_name, email=body.email, phone=body.phone,
                            org_id=body.org_id, org_note=body.org_note,
                            requested_roles=sorted({x.value for x in body.requested_roles}), reason=body.reason,
                            mfa_at_request=_mfa(request, claims))
    s.add(r)
    try:
        s.commit()
    except IntegrityError:
        s.rollback()
        raise HTTPException(409, "đã có yêu cầu đang chờ duyệt")
    # Nhật ký không ghi thư điện tử, điện thoại (dữ liệu cá nhân); chúng nằm trong yêu cầu.
    request.app.state.audit.record(_requester(request, claims), "identity.registration.submit", target_type="registration",
                                   target_id=r.id, after={"requested_roles": r.requested_roles,
                                                          "org_id": r.org_id and str(r.org_id), "org_note": r.org_note})
    return _mine_out(r)


@router.get("/registrations/mine")
def mine(claims: dict = Depends(verified_claims), s: Session = Depends(get_session)) -> dict:
    rows = s.scalars(select(RegistrationRequest).where(
        RegistrationRequest.issuer == str(claims["iss"]), RegistrationRequest.subject == str(claims["sub"]))
        .order_by(RegistrationRequest.created_at.desc()))
    return {"items": [_mine_out(r) for r in rows]}


@router.post("/registrations/mine/{reg_id}/withdraw")
def withdraw(reg_id: uuid.UUID, request: Request, claims: dict = Depends(unregistered_claims),
             s: Session = Depends(get_session)) -> dict:
    r = s.get(RegistrationRequest, reg_id, with_for_update=True)
    if r is None or (r.issuer, r.subject) != (str(claims["iss"]), str(claims["sub"])):
        raise HTTPException(404, "không có yêu cầu")
    if r.status != "pending":
        raise HTTPException(409, f"yêu cầu đã {r.status}")
    r.status, r.decided_at = "withdrawn", dt.datetime.now(dt.timezone.utc)
    s.commit()
    request.app.state.audit.record(_requester(request, claims), "identity.registration.withdraw", target_type="registration",
                                   target_id=r.id)
    return _mine_out(r)


# ---------- kỹ sư công nghệ thông tin ----------

@router.get("/registrations")
def list_requests(status: str | None = Query(None, pattern="^(pending|approved|rejected|withdrawn)$"),
                  limit: int = Query(200, ge=1, le=1000),
                  p: Principal = Depends(require(Perm.USER_MANAGE)), s: Session = Depends(get_session)) -> dict:
    q = select(RegistrationRequest).order_by(RegistrationRequest.created_at).limit(limit)
    if status:
        q = q.where(RegistrationRequest.status == status)
    return {"items": [_out(r) for r in s.scalars(q)]}


@router.get("/registrations/{reg_id}")
def get_request(reg_id: uuid.UUID, p: Principal = Depends(require(Perm.USER_MANAGE)), s: Session = Depends(get_session)) -> dict:
    r = s.get(RegistrationRequest, reg_id)
    if r is None:
        raise HTTPException(404, "không có yêu cầu")
    return _out(r)


@router.post("/registrations/{reg_id}/approve")
def approve(reg_id: uuid.UUID, body: ApproveIn, request: Request,
            p: Principal = Depends(require(Perm.USER_MANAGE, target_type="registration", target_param="reg_id")),
            s: Session = Depends(get_session)) -> dict:
    """Duyệt: tạo tài khoản với vai trò kỹ sư CNTT chọn. Khách hàng phải thuộc đơn vị khách hàng và có hạn tài khoản."""
    r = s.get(RegistrationRequest, reg_id, with_for_update=True)
    if r is None:
        raise HTTPException(404, "không có yêu cầu")
    if r.status != "pending":
        raise HTTPException(409, f"yêu cầu đã {r.status}")
    _check_roles(body.roles)
    roles = sorted({x for x in body.roles}, key=lambda x: x.value)
    org_id = body.org_id or r.org_id
    org = s.get(Organization, org_id) if org_id else None
    if org_id and org is None:
        raise HTTPException(422, "không có đơn vị này")
    now = dt.datetime.now(dt.timezone.utc)
    customer = [x for x in roles if x in CUSTOMER_ROLES]
    if customer:
        if len(customer) != len(roles):
            raise HTTPException(422, "không cấp chung vai trò khách hàng với vai trò nội bộ trên một tài khoản")
        if org is None or org.kind != "customer":
            raise HTTPException(422, "tài khoản khách hàng phải thuộc một đơn vị khách hàng (org_id)")
        if body.expires_at is None or body.expires_at <= now:
            raise HTTPException(422, "tài khoản khách hàng phải có hạn (expires_at) trong tương lai: hết hạn theo đợt thử")
    elif org is not None and org.kind == "customer":
        raise HTTPException(422, "người của đơn vị khách hàng chỉ nhận vai trò khách hàng")
    if s.scalar(select(UserAccount.id).where(UserAccount.issuer == r.issuer, UserAccount.subject == r.subject)):
        raise HTTPException(409, "danh tính này đã có tài khoản B1")
    u = UserAccount(issuer=r.issuer, subject=r.subject, display_name=body.display_name or r.display_name, org_id=org_id,
                    expires_at=body.expires_at)
    s.add(u)
    s.flush()
    grants = [RoleAssignment(user_id=u.id, role=x.value, granted_by=p.user_id) for x in roles]
    s.add_all(grants)
    r.status, r.decided_at, r.decided_by, r.decision_note, r.user_id = "approved", now, p.user_id, body.note, u.id
    s.commit()
    granted = [x.value for x in roles]
    request.app.state.audit.record(p.actor(), "identity.registration.approve", target_type="registration", target_id=r.id,
                                   before={"status": "pending", "requested_roles": r.requested_roles},
                                   after={"status": "approved", "user_id": str(u.id), "roles": granted,
                                          "org_id": org_id and str(org_id), "expires_at": body.expires_at})
    request.app.state.audit.record(p.actor(), "identity.user.create", target_type="user", target_id=u.id,
                                   after={"registration_id": str(r.id), "roles": granted, "org_id": org_id and str(org_id),
                                          "expires_at": body.expires_at})
    return _out(r)


@router.post("/registrations/{reg_id}/reject")
def reject(reg_id: uuid.UUID, body: RejectIn, request: Request,
           p: Principal = Depends(require(Perm.USER_MANAGE, target_type="registration", target_param="reg_id")),
           s: Session = Depends(get_session)) -> dict:
    r = s.get(RegistrationRequest, reg_id, with_for_update=True)
    if r is None:
        raise HTTPException(404, "không có yêu cầu")
    if r.status != "pending":
        raise HTTPException(409, f"yêu cầu đã {r.status}")
    r.status, r.decided_at, r.decided_by, r.decision_note = "rejected", dt.datetime.now(dt.timezone.utc), p.user_id, body.note
    s.commit()
    request.app.state.audit.record(p.actor(), "identity.registration.reject", target_type="registration", target_id=r.id,
                                   before={"status": "pending"}, after={"status": "rejected", "note": body.note})
    return _out(r)
