from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from b1.auth import Principal, current_principal, has, require
from b1.db import get_session
from b1.identity.roles import Perm
from b1.registry.api import check_own, dump, my_customer, require_my_customer
from b1.registry.models import Aircraft, Customer, Document
from b1.scheduling.calendar import earliest_schedulable_day
from b1.scheduling.models import BlockReason, FlightRequest, RequestItem, SchedulingRun
from b1.scheduling.service import STATUS_VI, ItemIn, RequestError, effective_group, order_key

router = APIRouter(prefix="/v1/scheduling", tags=["Xếp lịch"])


class ItemBody(BaseModel):
    day: dt.date
    slot: int = Field(ge=0)


class RequestBody(BaseModel):
    aircraft_id: uuid.UUID
    pilot_id: uuid.UUID
    priority_group: int = Field(default=3, ge=1, le=4, description="Nhóm ưu tiên theo Phụ lục 05 của Đề án Hành lang")
    bvlos: bool = True
    priority_basis: str | None = Field(default=None, max_length=300, description="Căn cứ xin nhóm 1 hoặc 2; Trưởng bộ phận xác nhận mới tính")
    block_ids: list[str] = Field(min_length=1)
    items: list[ItemBody] = Field(min_length=1)


class ParamBody(BaseModel):
    value: Any


def _svc(request: Request):
    return request.app.state.scheduling


def _out(request: Request, s: Session, r: FlightRequest, missing=None) -> dict:
    items = s.scalars(select(RequestItem).where(RequestItem.request_id == r.id).order_by(RequestItem.day, RequestItem.slot)).all()
    out = dump(r)
    pos = _svc(request).item_positions(r, items)
    out["items"] = [{**dump(i), "position": pos.get(i.id)} for i in items]
    out["queue_position"] = _svc(request).queue_position(r)
    if missing is not None:
        out["missing"] = [m.as_dict() for m in missing]
    if r.kind == "area" and getattr(request.app.state, "area", None) is not None:
        out["area"] = request.app.state.area.for_request(r.id)
    return out


@router.post("/requests", status_code=201)
def submit(body: RequestBody, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN)),
           s: Session = Depends(get_session)) -> dict:
    c = require_my_customer(request, p, write=True)
    try:
        r, missing = _svc(request).submit(p.actor(), c.id, aircraft_id=body.aircraft_id, pilot_id=body.pilot_id,
                                          priority_group=body.priority_group, bvlos=body.bvlos, block_ids=body.block_ids,
                                          items=[ItemIn(i.day, i.slot) for i in body.items], priority_basis=body.priority_basis)
    except RequestError as e:
        raise HTTPException(422, str(e))
    out = _out(request, s, r, missing)
    out["warnings"] = _late_warnings(request, [i.day for i in body.items]) + _svc(request).submit_warnings(r)
    return out


class CheckBody(BaseModel):
    aircraft_id: uuid.UUID
    pilot_id: uuid.UUID
    bvlos: bool = True
    items: list[ItemBody] = Field(min_length=1, max_length=40)


@router.post("/check")
def check(body: CheckBody, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN))) -> dict:
    """Kiểm trước khi nộp: hồ sơ còn thiếu gì cho từng khung đã chọn, cảnh báo trùng giờ và bảo hiểm. Không lưu yêu cầu."""
    c = my_customer(request, p)
    ac = request.app.state.registry.aircraft(body.aircraft_id)
    if c is None or ac is None or ac["customer_id"] != c.id:
        raise HTTPException(404, "không có phương tiện")
    try:
        missing, warnings = _svc(request).check_draft(c.id, aircraft_id=body.aircraft_id, pilot_id=body.pilot_id, bvlos=body.bvlos,
                                                      items=[ItemIn(i.day, i.slot) for i in body.items])
    except RequestError as e:
        raise HTTPException(422, str(e))
    return {"eligible": not missing, "missing": [m.as_dict() for m in missing], "warnings": warnings}


class ReadyBody(BaseModel):
    pilot_id: uuid.UUID
    bvlos: bool = True
    item: ItemBody


@router.post("/check-aircraft")
def check_aircraft(body: ReadyBody, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN))) -> dict:
    """Phương tiện nào của khách đủ hồ sơ với người điều khiển và khung này: một lượt gọi cho mọi phương tiện đang dùng."""
    c = my_customer(request, p)
    if c is None:
        raise HTTPException(404, "tài khoản chưa gắn với khách hàng")
    try:
        ready = _svc(request).ready_aircraft(c.id, body.pilot_id, body.bvlos, ItemIn(body.item.day, body.item.slot))
    except RequestError as e:
        raise HTTPException(422, str(e))
    return {"items": [{"aircraft_id": str(k), "eligible": v} for k, v in ready.items()]}


def _late_warnings(request: Request, days: list[dt.date]) -> list[dict]:
    """Khung bay trước ngày sớm nhất mà kỳ xếp lịch tự động còn xếp được: nhận vẫn nhận, nhưng sẽ thành SLOT_PASSED nếu Trưởng
    bộ phận không chạy kỳ xếp lịch bằng tay. Báo để khách biết."""
    p = _svc(request).params()
    earliest = earliest_schedulable_day(dt.datetime.now(dt.timezone.utc), p)
    late = sorted({d for d in days if d < earliest})
    if not late:
        return []
    return [{"code": "AFTER_CUTOFF", "days": [str(d) for d in late], "earliest_day": str(earliest),
             "message": f"Kỳ xếp lịch tự động chạy lúc {p.run_time} các ngày làm việc và chỉ xếp khung từ ngày hôm sau. "
                        f"Khung ngày {', '.join(d.strftime('%d/%m/%Y') for d in late)} sẽ không được xếp tự động; "
                        f"ngày sớm nhất còn xếp được là {earliest.strftime('%d/%m/%Y')}."}]


@router.get("/requests")
def list_requests(request: Request, status: str | None = None, with_missing: bool = False, open: bool = False,
                  customer_id: uuid.UUID | None = None,
                  p: Principal = Depends(require(Perm.REQUEST_OWN, Perm.FLIGHT_READ_ALL)), s: Session = Depends(get_session)) -> dict:
    """`status` nhận nhiều giá trị cách nhau dấu phẩy. `with_missing=true` (cán bộ): kèm hồ sơ còn thiếu của từng yêu cầu,
    kiểm như kỳ xếp lịch, và khách hàng, khung bay, yêu cầu tranh cùng khung; dùng cho
    màn hình duyệt hồ sơ. `open=true`: chỉ yêu cầu còn khung đang chờ (bỏ yêu cầu xếp được một phần đã hết khung chờ)."""
    q = select(FlightRequest)
    if not has(p, Perm.FLIGHT_READ_ALL):
        c = my_customer(request, p)
        if c is None:
            return {"items": []}
        q = q.where(FlightRequest.customer_id == c.id)
    elif customer_id:
        q = q.where(FlightRequest.customer_id == customer_id)
    if status:
        q = q.where(FlightRequest.status.in_(status.split(",")))
    if open:
        q = q.where(select(RequestItem.id).where(RequestItem.request_id == FlightRequest.id, RequestItem.status == "requested").exists())
    rows = s.scalars(q.order_by(FlightRequest.queue_at)).all()
    if not (with_missing and has(p, Perm.FLIGHT_READ_ALL)):
        live = set(s.scalars(select(RequestItem.request_id).where(
            RequestItem.request_id.in_([r.id for r in rows]), RequestItem.status.in_(("requested", "scheduled")),
            RequestItem.ends_at > dt.datetime.now(dt.timezone.utc))))
        return {"items": [{**dump(r), "active": r.id in live} for r in rows]}  # active: còn khung chờ xếp hoặc chưa bay
    names = dict(s.execute(select(Customer.id, Customer.name).where(Customer.id.in_({r.customer_id for r in rows}))).all())
    now = dt.datetime.now(dt.timezone.utc)
    rank = {r.id: n for n, r in enumerate(sorted((r for r in rows if r.status in ("provisional", "queued", "partial")),
                                                 key=lambda r: order_key(r, now)), 1)}
    rivals = _svc(request).rivals([r for r in rows if r.id in rank], now)
    out = []
    for r in rows:
        its = s.scalars(select(RequestItem).where(RequestItem.request_id == r.id).order_by(RequestItem.day, RequestItem.slot)).all()
        o = dump(r)
        o["customer_name"] = names.get(r.customer_id)
        o["items"] = [dump(i) for i in its]
        todo = [i for i in its if i.status == "requested"]
        o["rank"] = rank.get(r.id)  # thứ tự xét trong các yêu cầu đang chờ
        o["exemptions"] = _svc(request).registry.exemptions(r.aircraft_id, r.bvlos)
        o["rivals"] = rivals.get(r.id, [])
        o["effective_group"] = effective_group(r)
        o["hold_expired"] = bool(r.provisional and r.hold_until and r.hold_until < now)
        o["missing"] = [{**m.as_dict(), "waiting_on": _waiting_on(s, r, m.rule)}
                        for m in _svc(request)._check(r, todo or its).missing] if its else []
        o["insurance_due"] = _svc(request).insurance_due(r, todo) if todo and not o["missing"] else None
        out.append(o)
    return {"items": out}


@router.get("/at-risk")
def at_risk(request: Request, p: Principal = Depends(require(Perm.FLIGHT_READ_ALL)), s: Session = Depends(get_session)) -> dict:
    """Chuyến đã xếp, chưa bay, mà hồ sơ không còn đủ (CT hỏng, giấy tờ hết hạn hoặc bị từ chối, khách bị tạm ngừng). B1 giữ lịch
    nhưng không cho phép cất cánh; Trưởng bộ phận nhắc khách bổ sung hoặc từ chối yêu cầu."""
    rows = _svc(request).flights_at_risk()
    names = dict(s.execute(select(Customer.id, Customer.name).where(Customer.id.in_({r.customer_id for r, _, _ in rows}))).all())
    return {"items": [{"request_id": r.id, "queue_no": r.queue_no, "customer_id": r.customer_id,
                       "customer_name": names.get(r.customer_id), "uas_id": r.uas_id, "block_ids": r.block_ids, "item": dump(i),
                       "missing": [{**m.as_dict(), "waiting_on": _waiting_on(s, r, m.rule)} for m in ms]} for r, i, ms in rows]}


# Quy tắc hồ sơ -> loại giấy tờ thoả nó (b1.registry.service.eligibility).
_RULE_DOCS = {"REGISTRATION": ("registration_certificate", "temporary_registration"), "TECHNICAL_STATUS": ("technical_status_certificate",),
              "PILOT_LICENCE": ("pilot_licence",), "PERMIT": ("test_permit", "flight_permit"),
              "PERMIT_SCOPE": ("test_permit", "flight_permit"), "INSURANCE": ("insurance",)}


def _waiting_on(s: Session, r: FlightRequest, rule: str) -> str:
    """Mục thiếu đang chờ ai: `head` (giấy tờ đã nộp hoặc thiết bị đã khai, chờ Trưởng bộ phận xác nhận), `technician` (CT-1…8),
    `reopen` (khách đang bị tạm ngừng, chờ Trưởng bộ phận mở lại), `customer` (khách chưa nộp, chưa khai). Để màn hình duyệt nói rõ Trưởng bộ phận có việc để làm hay phải chờ khách."""
    if rule == "CONFORMANCE":
        return "technician"
    if rule == "FLIGHT_MGMT_DEVICE":
        ac = s.get(Aircraft, r.aircraft_id)
        return "head" if ac is not None and ac.flight_mgmt_device_id else "customer"
    if rule == "OWNERSHIP":
        cu = s.get(Customer, r.customer_id)
        return "reopen" if cu is not None and cu.status != "active" else "customer"
    kinds = _RULE_DOCS.get(rule)
    if not kinds:
        return "customer"
    owners = [r.aircraft_id, r.pilot_id, r.customer_id]
    sub = s.scalar(select(Document.id).where(Document.status == "submitted", Document.kind.in_(kinds),
                                             Document.owner_id.in_(owners)).limit(1))
    return "head" if sub else "customer"


def _load(request: Request, p: Principal, s: Session, request_id: uuid.UUID, write: bool = False) -> FlightRequest:
    r = s.get(FlightRequest, request_id)
    if r is None:
        raise HTTPException(404, "không có yêu cầu")
    if not (write and has(p, Perm.SCHEDULE_MANAGE)):
        check_own(request, p, r.customer_id, write=write)
    return r


@router.get("/requests/{request_id}")
def get_request(request_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN, Perm.FLIGHT_READ_ALL)),
                s: Session = Depends(get_session)) -> dict:
    r = _load(request, p, s, request_id)
    out = _out(request, s, r)
    out["block_reasons"] = [dump(b) for b in s.scalars(select(BlockReason).where(BlockReason.request_id == r.id)
                                                       .order_by(BlockReason.at)).all()]
    if r.status in ("provisional", "queued", "partial"):
        todo = s.scalars(select(RequestItem).where(RequestItem.request_id == r.id, RequestItem.status == "requested")).all()
        out["missing"] = [m.as_dict() for m in _svc(request)._check(r, todo).missing] if todo else []
    return out


@router.post("/requests/{request_id}/recheck")
def recheck(request_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN)),
            s: Session = Depends(get_session)) -> dict:
    _load(request, p, s, request_id, write=True)
    r, missing = _svc(request).recheck(p.actor(), request_id)
    s.expire_all()
    return _out(request, s, s.get(FlightRequest, r.id), missing)


@router.post("/requests/{request_id}/cancel")
def cancel(request_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN, Perm.SCHEDULE_MANAGE)),
           s: Session = Depends(get_session)) -> dict:
    r = _load(request, p, s, request_id, write=True)
    if r.status in ("cancelled", "expired", "rejected"):
        raise HTTPException(409, f"yêu cầu đang ở trạng thái: {STATUS_VI.get(r.status, r.status)}")
    try:
        _svc(request).cancel(p.actor(), request_id)
    except RequestError as e:
        raise HTTPException(409, str(e))
    s.expire_all()
    return _out(request, s, s.get(FlightRequest, request_id))


@router.post("/requests/{request_id}/items/{item_id}/cancel")
def cancel_item(request_id: uuid.UUID, item_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN)),
                s: Session = Depends(get_session)) -> dict:
    """Khách bỏ một khung của yêu cầu nhiều khung, giữ các khung còn lại. Bỏ khung cuối cùng thì yêu cầu thành đã huỷ."""
    _load(request, p, s, request_id, write=True)
    it = s.get(RequestItem, item_id)
    if it is None or it.request_id != request_id:
        raise HTTPException(404, "không có khung này")
    try:
        _svc(request).cancel_item(p.actor(), request_id, item_id)
    except RequestError as e:
        raise HTTPException(409, str(e))
    s.expire_all()
    return _out(request, s, s.get(FlightRequest, request_id))


class PriorityBody(BaseModel):
    group: int = Field(ge=1, le=4)


@router.post("/requests/{request_id}/priority")
def set_priority(request_id: uuid.UUID, body: PriorityBody, request: Request, p: Principal = Depends(require(Perm.SCHEDULE_MANAGE)),
                 s: Session = Depends(get_session)) -> dict:
    """Trưởng bộ phận xác nhận nhóm ưu tiên khách khai, hoặc đổi nhóm. Nhóm 1, 2 chưa xác nhận được xét như nhóm 3."""
    if s.get(FlightRequest, request_id) is None:
        raise HTTPException(404, "không có yêu cầu")
    try:
        _svc(request).set_priority(p.actor(), request_id, body.group)
    except RequestError as e:
        raise HTTPException(409, str(e))
    s.expire_all()
    return _out(request, s, s.get(FlightRequest, request_id))


class RejectBody(BaseModel):
    note: str = Field(min_length=5, max_length=300, description="Lý do, khách hàng đọc được")


@router.post("/requests/{request_id}/approve")
def approve(request_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.SCHEDULE_MANAGE)),
            s: Session = Depends(get_session)) -> dict:
    """Trưởng bộ phận duyệt yêu cầu đủ hồ sơ: xếp ngay các khung còn chờ (cùng giới hạn khối, hành lang như kỳ 16:00), tạo
    chuyến "đã xếp lịch" và báo khách. Ai duyệt trước được khung trước. Hồ sơ chưa đủ hoặc không còn khung chờ: 409."""
    if s.get(FlightRequest, request_id) is None:
        raise HTTPException(404, "không có yêu cầu")
    try:
        run = _svc(request).approve(p.actor(), request_id)
    except RequestError as e:
        raise HTTPException(409, str(e))
    s.expire_all()
    out = _out(request, s, s.get(FlightRequest, request_id))
    out["run"] = dump(run)
    return out


@router.post("/requests/{request_id}/reject")
def reject(request_id: uuid.UUID, body: RejectBody, request: Request, p: Principal = Depends(require(Perm.SCHEDULE_MANAGE)),
           s: Session = Depends(get_session)) -> dict:
    """Trưởng bộ phận từ chối yêu cầu, ghi lý do: huỷ các khung chưa bay (và chuyến đã xếp), báo khách."""
    if s.get(FlightRequest, request_id) is None:
        raise HTTPException(404, "không có yêu cầu")
    try:
        _svc(request).reject(p.actor(), request_id, body.note.strip())
    except RequestError as e:
        raise HTTPException(409, str(e))
    s.expire_all()
    return _out(request, s, s.get(FlightRequest, request_id))


@router.get("/availability")
def availability(start: dt.date, end: dt.date, request: Request, p: Principal = Depends(current_principal)) -> dict:
    """Công khai cho mọi tài khoản: khung còn trống, số khung đang chờ (Mục 4.3)."""
    if (end - start).days > 62 or end < start:
        raise HTTPException(422, "khoảng tra tối đa 62 ngày")
    p = _svc(request).params()
    return {"items": _svc(request).availability(start, end),
            "earliest_schedulable_day": str(earliest_schedulable_day(dt.datetime.now(dt.timezone.utc), p)), "run_time": p.run_time}


@router.get("/queue")
def public_queue(request: Request, p: Principal = Depends(current_principal), s: Session = Depends(get_session)) -> dict:
    """Công khai số thứ tự và vị trí trong hàng chờ, không lộ tên khách hàng."""
    waiting = s.scalars(_svc(request)._waiting()).all()
    rows = sorted(({"queue_no": r.queue_no, "queue_at": r.queue_at, "priority_group": r.priority_group,
                    "position": _svc(request).queue_position(r)} for r in waiting), key=lambda x: x["position"])
    return {"items": rows}


@router.post("/runs", status_code=201)
def run(request: Request, as_of: dt.datetime | None = None, p: Principal = Depends(require(Perm.SCHEDULE_MANAGE))) -> dict:
    """Chạy kỳ xếp lịch ngay (thường chạy tự động 16:00 bằng `python -m b1.scheduling.cron`)."""
    r = _svc(request).run(p.actor(), as_of)
    return dump(r)


@router.get("/runs/{run_id}")
def get_run(run_id: uuid.UUID, p: Principal = Depends(require(Perm.SCHEDULE_MANAGE, Perm.FLIGHT_READ_ALL)),
            s: Session = Depends(get_session)) -> dict:
    r = s.get(SchedulingRun, run_id)
    if r is None:
        raise HTTPException(404, "không có")
    return dump(r)


@router.get("/params")
def get_params(request: Request, p: Principal = Depends(current_principal)) -> dict:
    return _svc(request).params().__dict__


@router.put("/params/{key}")
def set_param(key: str, body: ParamBody, request: Request, p: Principal = Depends(require(Perm.SCHEDULE_MANAGE))) -> dict:
    try:
        return _svc(request).set_param(p.actor(), key, body.value).__dict__
    except RequestError as e:
        raise HTTPException(422, str(e))
