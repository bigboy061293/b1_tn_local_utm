"""API bay khu vực ngoài hành lang: khai phạm vi và thời gian trong bước đăng ký và đặt lịch.

Theo dõi, kiểm lại hồ sơ, huỷ dùng chung API xếp lịch (/v1/scheduling/requests/{id}...): yêu cầu bay khu vực là một yêu cầu
bay loại `area`, có thêm mục `area` (vùng đã chuẩn hoá, kết quả kiểm).
"""
from __future__ import annotations

import datetime as dt
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.orm import Session

from b1.area.service import AreaSpec, Window
from b1.auth import Principal, current_principal, has, require
from b1.db import get_session
from b1.identity.roles import Perm
from b1.registry.api import check_own, my_customer, require_my_customer
from b1.registry.models import Aircraft
from b1.scheduling.api import _load, _out
from b1.scheduling.models import FlightRequest
from b1.scheduling.service import RequestError

router = APIRouter(prefix="/v1/area", tags=["Bay khu vực ngoài hành lang"])


class CircleIn(BaseModel):
    center: tuple[float, float] = Field(description="[kinh độ, vĩ độ] WGS84")
    radius_m: float = Field(gt=0, description="Bán kính, mét")


class WindowIn(BaseModel):
    starts_at: dt.datetime = Field(description="RFC 3339, có múi giờ")
    ends_at: dt.datetime


class AreaIn(BaseModel):
    """Phạm vi và thời gian bay. Khai đúng một trong `geometry` hoặc `circle`; độ cao so với mặt đất (AGL)."""
    name: str = Field(min_length=1, max_length=80, description="Tên vùng, ví dụ: cánh đồng ấp ..., khu công nghiệp ...")
    geometry: dict | None = Field(default=None, description="GeoJSON Polygon WGS84 (một vòng ngoài, không lỗ)")
    circle: CircleIn | None = None
    floor_m: float = Field(default=0.0, ge=0, description="Sàn, mét so với mặt đất")
    ceiling_m: float = Field(gt=0, description="Trần, mét so với mặt đất")
    windows: list[WindowIn] = Field(min_length=1, max_length=10, description="Một hoặc nhiều khung giờ bay")

    @model_validator(mode="after")
    def _one_shape(self):
        if (self.geometry is None) == (self.circle is None):
            raise ValueError("khai đúng một trong hai: geometry hoặc circle")
        return self

    def spec(self) -> AreaSpec:
        return AreaSpec(name=self.name, floor_m=self.floor_m, ceiling_m=self.ceiling_m,
                        windows=[Window(w.starts_at, w.ends_at) for w in self.windows], geometry=self.geometry,
                        center=tuple(self.circle.center) if self.circle else None,
                        radius_m=self.circle.radius_m if self.circle else None)


class CheckIn(AreaIn):
    aircraft_id: uuid.UUID | None = Field(default=None, description="Có thì kiểm cả phạm vi giấy phép bay của phương tiện")


class AreaRequestIn(AreaIn):
    aircraft_id: uuid.UUID
    pilot_id: uuid.UUID
    priority_group: int = Field(default=3, ge=1, le=4, description="Nhóm ưu tiên theo Phụ lục 05 của Đề án Hành lang")
    priority_basis: str | None = Field(default=None, max_length=300, description="Bắt buộc khi khai nhóm 1 hoặc 2 (ít nhất 5 ký tự), để Trưởng bộ phận đối chiếu")
    bvlos: bool = True


def _svc(request: Request):
    return request.app.state.area


@router.post("/check")
def check(body: CheckIn, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN, Perm.SCHEDULE_MANAGE)),
          s: Session = Depends(get_session)) -> dict:
    """Kiểm trước vùng và giờ (không ghi gì): lỗi chặn, cảnh báo, ràng buộc chạm vùng, phạm vi giấy phép bay (khi có
    aircraft_id), chuyến đã xếp trùng giờ không tách biệt."""
    svc = _svc(request)
    chk = svc.check(body.spec())
    if chk.ok and body.aircraft_id is not None:
        ac = s.get(Aircraft, body.aircraft_id)
        if ac is None:
            raise HTTPException(404, "không có phương tiện")
        if not has(p, Perm.SCHEDULE_MANAGE):
            check_own(request, p, ac.customer_id)
        miss, exceeded = svc.permit_check(ac.id, chk.polygon, body.floor_m, body.ceiling_m,
                                          [(w.starts_at, w.ends_at) for w in body.windows])
        (chk.problems if exceeded else chk.warnings).extend(m.detail for m in miss)
        chk.problems += svc.quota_problems(ac.customer_id, chk.polygon, body.spec())
        chk.ok = not chk.problems
    out = chk.as_dict()
    if chk.polygon:
        out["busy"] = svc.busy(chk.polygon, body.floor_m, body.ceiling_m, [(w.starts_at, w.ends_at) for w in body.windows])
    return out


@router.post("/requests", status_code=201)
def submit(body: AreaRequestIn, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN)),
           s: Session = Depends(get_session)) -> dict:
    """Nộp yêu cầu bay khu vực: kiểm vùng và giờ, kiểm hồ sơ, cấp số KV-… (đủ hồ sơ) hoặc số tạm; xét ở kỳ xếp lịch 16:00."""
    c = require_my_customer(request, p, write=True)
    try:
        r, missing, chk = _svc(request).submit(p.actor(), c.id, aircraft_id=body.aircraft_id, pilot_id=body.pilot_id,
                                               priority_group=body.priority_group, bvlos=body.bvlos, spec=body.spec(), priority_basis=body.priority_basis)
    except RequestError as e:
        raise HTTPException(422, str(e))
    out = _out(request, s, s.get(FlightRequest, r.id), missing)
    busy = _svc(request).busy(chk.polygon, body.floor_m, body.ceiling_m, [(w.starts_at, w.ends_at) for w in body.windows])
    out["warnings"] = chk.warnings + ([f"trùng giờ và không tách biệt với chuyến đã xếp ({', '.join(sorted({b['queue_no'] for b in busy}))}): "
                                       "khung này sẽ không xếp được, nên điều chỉnh vùng hoặc giờ"] if busy else []) \
        + [w["message"] for w in request.app.state.scheduling.submit_warnings(r)]
    return out


@router.put("/requests/{request_id}")
def amend(request_id: uuid.UUID, body: AreaIn, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN)),
          s: Session = Depends(get_session)) -> dict:
    """Điều chỉnh vùng, trần, giờ bay khi chưa có khung nào được xếp; kiểm lại như khi nộp (kể cả phạm vi giấy phép bay)."""
    _load(request, p, s, request_id, write=True)
    try:
        r, chk = _svc(request).amend(p.actor(), request_id, body.spec())
    except RequestError as e:
        raise HTTPException(422 if "chỉ điều chỉnh" not in str(e) else 409, str(e))
    s.expire_all()
    out = _out(request, s, s.get(FlightRequest, request_id))
    out["warnings"] = chk.warnings
    return out


@router.get("/occupancy")
def occupancy(start: dt.datetime, end: dt.datetime, request: Request, p: Principal = Depends(current_principal)) -> dict:
    """Công khai cho mọi tài khoản: vùng bay khu vực đã xếp lịch trong khoảng giờ (không lộ khách hàng), tối đa 14 ngày."""
    if end <= start or end - start > dt.timedelta(days=14):
        raise HTTPException(422, "khoảng tra tối đa 14 ngày")
    return {"items": _svc(request).occupancy(start, end)}
