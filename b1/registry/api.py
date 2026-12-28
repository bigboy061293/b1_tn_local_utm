from __future__ import annotations

import datetime as dt
import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from b1.auth import Principal, has, require
from b1.connectors.i02 import NotAvailable
from b1.db import get_session
from b1.identity.roles import Perm
from b1.registry.service import VN, latest_ct_first
from b1.registry.models import CT_TESTS, DOC_KIND_NAMES, DOC_KINDS, DOC_OWNERS, Aircraft, ConformanceResult, Customer, Document, Pilot

router = APIRouter(prefix="/v1/registry", tags=["Đăng ký và hồ sơ"])
OWN_OR_ALL = (Perm.REQUEST_OWN, Perm.FLIGHT_READ_ALL)


def dump(o) -> dict:
    return {c.name: getattr(o, c.name) for c in o.__table__.columns}


def _audit(request: Request, p: Principal, action: str, obj, before=None, after=None, outcome="ok", detail=None):
    request.app.state.audit.record(p.actor(), action, outcome, target_type=obj.__tablename__, target_id=obj.id,
                                   before=before, after=after, detail=detail)


def _dossier_changed(request: Request, p: Principal, **who) -> None:
    """Báo dịch vụ xếp lịch: hồ sơ vừa đổi, kiểm lại các chuyến đã xếp của phương tiện, người điều khiển hoặc khách hàng này."""
    request.app.state.scheduling.watch_dossiers(p.actor(), **who)


def my_customer(request: Request, p: Principal) -> Customer | None:
    return request.app.state.registry.customer_of_org(p.org_id)


def check_own(request: Request, p: Principal, customer_id: uuid.UUID, write: bool = False) -> None:
    """Khách hàng chỉ thấy, sửa hồ sơ của mình; cán bộ có quyền đọc toàn bộ chỉ đọc."""
    if not write and has(p, Perm.FLIGHT_READ_ALL):
        return
    c = my_customer(request, p) if has(p, Perm.REQUEST_OWN) else None
    if c is None or c.id != customer_id:
        request.app.state.audit.record(p.actor(), "registry.access", "denied", target_type="customer", target_id=customer_id,
                                       detail={"reason": "không phải hồ sơ của mình", "path": request.url.path})
        raise HTTPException(403, "không phải hồ sơ của khách hàng này")


def _get(s: Session, model, id_):
    o = s.get(model, id_)
    if o is None:
        raise HTTPException(404, "không có")
    return o


# --- Khách hàng -------------------------------------------------------------------------------------------------------

class CustomerIn(BaseModel):
    org_id: uuid.UUID
    name: str = Field(min_length=1, max_length=200)
    unified_id: str | None = Field(default=None, max_length=64)
    tier: Literal["A", "B", "C"] = "C"
    kind: Literal["operator", "training"] = "operator"


class CustomerPatch(BaseModel):
    tier: Literal["A", "B", "C"] | None = None
    status: Literal["active", "suspended"] | None = None
    status_note: str | None = Field(default=None, max_length=300, description="Lý do tạm ngừng, khách đọc được; bắt buộc khi tạm ngừng")


@router.post("/customers", status_code=201)
def create_customer(body: CustomerIn, request: Request, p: Principal = Depends(require(Perm.CUSTOMER_MANAGE)),
                    s: Session = Depends(get_session)) -> dict:
    if s.scalar(select(Customer).where(Customer.org_id == body.org_id)):
        raise HTTPException(409, "tổ chức này đã có hồ sơ khách hàng")
    c = Customer(**body.model_dump())
    s.add(c)
    s.commit()
    _audit(request, p, "registry.customer.create", c, after=dump(c))
    return dump(c)


@router.patch("/customers/{customer_id}")
def patch_customer(customer_id: uuid.UUID, body: CustomerPatch, request: Request,
                   p: Principal = Depends(require(Perm.CUSTOMER_MANAGE)), s: Session = Depends(get_session)) -> dict:
    c = _get(s, Customer, customer_id)
    before = dump(c)
    note = (body.status_note or "").strip()
    if body.status == "suspended" and c.status != "suspended" and len(note) < 5:
        raise HTTPException(422, "ghi lý do tạm ngừng (ít nhất 5 ký tự), khách hàng đọc được")
    if body.tier is not None:
        c.tier = body.tier
    if body.status is not None:
        c.status, c.status_note = body.status, note or None
    s.commit()
    _audit(request, p, "registry.customer.update", c, before, dump(c))
    sched, notify = request.app.state.scheduling, request.app.state.notify
    if c.tier != before["tier"]:
        sched.set_tier(c.id, c.tier)
    if c.status != before["status"]:
        if c.status == "suspended":
            notify.notify(c.id, "suspended", "Khách hàng bị tạm ngừng", f"Lý do: {note}. Không nộp được yêu cầu và giấy tờ mới; chuyến đã xếp vẫn "
                          "giữ lịch nhưng không được cho phép cất cánh. Liên hệ Trưởng bộ phận quản lý hành lang.")
        else:
            notify.notify(c.id, "reactivated", "Khách hàng hoạt động trở lại", "Đã nộp được yêu cầu và giấy tờ như trước.")
        _dossier_changed(request, p, customer_id=c.id)
    return dump(c)


@router.get("/customers")
def list_customers(p: Principal = Depends(require(Perm.FLIGHT_READ_ALL)), s: Session = Depends(get_session)) -> dict:
    """Cán bộ: mọi hồ sơ khách hàng, kèm số phương tiện, người điều khiển, giấy tờ chờ xác nhận."""
    out = []
    for c in s.scalars(select(Customer).order_by(Customer.name)).all():
        o = dump(c)
        o["aircraft"] = len(s.scalars(select(Aircraft.id).where(Aircraft.customer_id == c.id)).all())
        o["pilots"] = len(s.scalars(select(Pilot.id).where(Pilot.customer_id == c.id)).all())
        o["documents_pending"] = len(s.scalars(select(Document.id).where(Document.customer_id == c.id,
                                                                          Document.status == "submitted")).all())
        out.append(o)
    return {"items": out}


@router.get("/review")
def review_queue(p: Principal = Depends(require(Perm.REGISTRY_VERIFY, Perm.CONFORMANCE_RECORD, Perm.FLIGHT_READ_ALL)),
                 s: Session = Depends(get_session)) -> dict:
    """Việc chờ cán bộ (màn hình /ops/registry): giấy tờ đã nộp chưa xác nhận, thiết bị quản lý hoạt động bay chưa xác nhận.
    Mỗi mục kèm tên khách hàng và chủ giấy tờ (UAS ID hoặc tên người điều khiển) để khỏi tra thêm."""
    names = dict(s.execute(select(Customer.id, Customer.name)).all())
    ac = {a.id: a for a in s.scalars(select(Aircraft)).all()}
    pilots = dict(s.execute(select(Pilot.id, Pilot.full_name)).all())

    def owner(d: Document) -> str:
        if d.owner_type == "aircraft":
            return ac[d.owner_id].uas_id if d.owner_id in ac else str(d.owner_id)
        if d.owner_type == "pilot":
            return pilots.get(d.owner_id, str(d.owner_id))
        return names.get(d.owner_id, str(d.owner_id))

    docs = []
    for d in s.scalars(select(Document).where(Document.status == "submitted").order_by(Document.created_at)).all():
        o = dump(d)
        o["customer_name"], o["owner_label"] = names.get(d.customer_id), owner(d)
        docs.append(o)
    devices = [{**dump(a), "customer_name": names.get(a.customer_id)} for a in sorted(ac.values(), key=lambda a: a.created_at)
               if a.flight_mgmt_device_id and not a.flight_mgmt_device_verified]
    return {"documents": docs, "devices": devices}


@router.get("/customers/me")
def get_my_customer(request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN))) -> dict:
    c = my_customer(request, p)
    if c is None:
        raise HTTPException(404, "tài khoản chưa gắn với khách hàng")
    return dump(c)


# --- Người điều khiển, phương tiện ------------------------------------------------------------------------------------

class PilotIn(BaseModel):
    full_name: str = Field(max_length=200)
    unified_id: str | None = Field(default=None, max_length=64)

    @field_validator("full_name", "unified_id")
    @classmethod
    def _clean(cls, v: str | None, info) -> str | None:
        v = " ".join(v.split()) if v is not None else None
        if not v and info.field_name == "full_name":
            raise ValueError("nhập họ tên người điều khiển")
        return v or None


def norm_id(v: str | None) -> str | None:
    """Mã định danh phương tiện: bỏ mọi dấu cách, viết hoa, để cùng một máy không khai được hai lần."""
    return "".join(v.split()).upper() if v is not None else None


# Chặn số gõ nhầm (từng nhận 999999 kg); phương tiện bay không người lái dùng hành lang nhỏ hơn nhiều.
MAX_MTOW_KG, MAX_SPEED_MS = 5000, 200


def uas_id_warning(uas_id: str) -> str | None:
    """Số sê-ri ANSI/CTA-2063-A: 4 ký tự mã hãng, 1 ký tự độ dài (1–9, A–F), rồi đúng bấy nhiêu ký tự; không dùng chữ I, O.
    Chỉ nhắc, không chặn: máy tự chế, máy đời cũ có thể chưa có số đúng chuẩn."""
    m = re.fullmatch(r"[0-9A-HJ-NP-Z]{4}([1-9A-F])([0-9A-HJ-NP-Z]{1,15})", uas_id)
    if m and len(m[2]) == int(m[1], 16):
        return None
    return f"UAS ID {uas_id} không đúng dạng số sê-ri ANSI/CTA-2063-A; đối chiếu lại với nhãn trên máy và số máy phát qua Remote ID."


class AircraftIn(BaseModel):
    uas_id: str = Field(description="Số sê-ri ANSI/CTA-2063-A")
    vn_registration_no: str | None = Field(default=None, max_length=40)
    model: str | None = Field(default=None, max_length=100)
    mtow_kg: float = Field(gt=0, le=MAX_MTOW_KG)
    max_speed_ms: float = Field(gt=0, le=MAX_SPEED_MS)
    in_testing: bool = True
    flight_mgmt_device_id: str | None = Field(default=None, max_length=64)
    config_ref: str = Field(default="", max_length=100, description="Phiên bản phần mềm bay tự động và cấu hình vô tuyến")
    weather_limits: dict | None = None

    _norm = field_validator("uas_id", "vn_registration_no", mode="before")(lambda v: norm_id(v) if isinstance(v, str) else v)
    _strip = field_validator("flight_mgmt_device_id", "config_ref", "model")(lambda v: v.strip() if v else v)

    @field_validator("uas_id")
    @classmethod
    def _uas(cls, v: str) -> str:
        if not re.fullmatch(r"[A-Z0-9]{4,20}", v):
            raise ValueError("UAS ID gồm 4 đến 20 chữ cái không dấu và chữ số")
        return v


class AircraftPatch(BaseModel):
    vn_registration_no: str | None = Field(default=None, max_length=40)
    in_testing: bool | None = None
    flight_mgmt_device_id: str | None = Field(default=None, max_length=64)
    config_ref: str | None = Field(default=None, max_length=100)
    weather_limits: dict | None = None
    retired: bool | None = Field(default=None, description="true: ngừng dùng, không đặt lịch được nữa; false: dùng lại")

    _norm = field_validator("vn_registration_no")(lambda v: norm_id(v))
    _strip = field_validator("flight_mgmt_device_id", "config_ref")(lambda v: v.strip() if v else v)


def _aircraft_clash(s: Session, uas_id: str | None, reg_no: str | None, skip: uuid.UUID | None = None) -> str | None:
    """UAS ID hoặc số đăng ký đã có ở phương tiện khác, không phân biệt chữ hoa, chữ thường, dấu cách (kể cả hồ sơ cũ chưa chuẩn hoá)."""
    for col, v, name in ((Aircraft.uas_id, uas_id, "UAS ID"), (Aircraft.vn_registration_no, reg_no, "Số đăng ký Việt Nam")):
        if not v:
            continue
        q = select(Aircraft.id).where(func.upper(func.regexp_replace(col, r"\s", "", "g")) == v)
        if skip:
            q = q.where(Aircraft.id != skip)
        if s.scalar(q.limit(1)):
            return f"{name} {v} đã được đăng ký"
    return None


def _device_owner(s: Session, device_id: str | None, skip: uuid.UUID) -> str | None:
    """UAS ID của phương tiện khác đang dùng cùng mã thiết bị quản lý hoạt động bay đã xác nhận."""
    if not device_id:
        return None
    return s.scalar(select(Aircraft.uas_id).where(Aircraft.id != skip, Aircraft.retired.is_(False), Aircraft.flight_mgmt_device_verified.is_(True),
                                                  func.upper(func.regexp_replace(Aircraft.flight_mgmt_device_id, r"\s", "", "g"))
                                                  == norm_id(device_id)).limit(1))


def _require_my_customer(request: Request, p: Principal, write: bool = False) -> Customer:
    """`write`: khách đang bị tạm ngừng vẫn xem được hồ sơ của mình, không khai hoặc nộp thêm được."""
    c = my_customer(request, p)
    if c is None:
        raise HTTPException(403, "tài khoản chưa gắn với khách hàng")
    if write and c.status != "active":
        raise HTTPException(403, SUSPENDED + (f" Lý do: {c.status_note}." if c.status_note else ""))
    return c


SUSPENDED = "Khách hàng đang bị tạm ngừng; liên hệ Trưởng bộ phận quản lý hành lang."


@router.post("/pilots", status_code=201)
def create_pilot(body: PilotIn, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN)),
                 s: Session = Depends(get_session)) -> dict:
    c = _require_my_customer(request, p, write=True)
    if body.unified_id and s.scalar(select(Pilot.id).where(Pilot.customer_id == c.id, func.lower(Pilot.unified_id) == body.unified_id.lower()).limit(1)):
        raise HTTPException(409, f"đã có người điều khiển mang mã định danh {body.unified_id}")
    o = Pilot(customer_id=c.id, **body.model_dump())
    s.add(o)
    s.commit()
    _audit(request, p, "registry.pilot.create", o, after=dump(o))
    return dump(o)


@router.get("/pilots")
def list_pilots(request: Request, customer_id: uuid.UUID | None = None, p: Principal = Depends(require(*OWN_OR_ALL)),
                s: Session = Depends(get_session)) -> dict:
    if not has(p, Perm.FLIGHT_READ_ALL):
        customer_id = _require_my_customer(request, p).id
    q = select(Pilot) if customer_id is None else select(Pilot).where(Pilot.customer_id == customer_id)
    return {"items": [dump(o) for o in s.scalars(q).all()]}


@router.post("/aircraft", status_code=201)
def create_aircraft(body: AircraftIn, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN)),
                    s: Session = Depends(get_session)) -> dict:
    c = _require_my_customer(request, p, write=True)
    if clash := _aircraft_clash(s, body.uas_id, body.vn_registration_no):
        raise HTTPException(409, clash)
    o = Aircraft(customer_id=c.id, **body.model_dump())
    s.add(o)
    s.commit()
    _audit(request, p, "registry.aircraft.create", o, after=dump(o))
    warn = [w] if (w := uas_id_warning(o.uas_id)) else []
    if other := _device_owner(s, o.flight_mgmt_device_id, o.id):
        warn.append(f"Mã thiết bị {o.flight_mgmt_device_id} đang gắn với phương tiện {other}; mỗi thiết bị chỉ dùng cho một máy.")
    return {**dump(o), "warnings": warn}


@router.get("/aircraft")
def list_aircraft(request: Request, customer_id: uuid.UUID | None = None, p: Principal = Depends(require(*OWN_OR_ALL)),
                  s: Session = Depends(get_session)) -> dict:
    if not has(p, Perm.FLIGHT_READ_ALL):
        customer_id = _require_my_customer(request, p).id
    q = select(Aircraft) if customer_id is None else select(Aircraft).where(Aircraft.customer_id == customer_id)
    return {"items": [dump(o) for o in s.scalars(q).all()]}


@router.get("/aircraft/{aircraft_id}")
def get_aircraft(aircraft_id: uuid.UUID, request: Request, p: Principal = Depends(require(*OWN_OR_ALL)),
                 s: Session = Depends(get_session)) -> dict:
    o = _get(s, Aircraft, aircraft_id)
    check_own(request, p, o.customer_id)
    return dump(o)


@router.patch("/aircraft/{aircraft_id}")
def patch_aircraft(aircraft_id: uuid.UUID, body: AircraftPatch, request: Request,
                   p: Principal = Depends(require(Perm.REQUEST_OWN)), s: Session = Depends(get_session)) -> dict:
    o = _get(s, Aircraft, aircraft_id)
    check_own(request, p, o.customer_id, write=True)
    _require_my_customer(request, p, write=True)
    before = dump(o)
    changes = body.model_dump(exclude_unset=True)
    for k in ("in_testing", "config_ref", "retired"):  # các cột không nhận giá trị trống
        if k in changes and changes[k] is None:
            del changes[k]
    for k in ("vn_registration_no", "flight_mgmt_device_id"):
        if changes.get(k) == "":
            changes[k] = None
    if clash := _aircraft_clash(s, None, changes.get("vn_registration_no"), skip=o.id):
        raise HTTPException(409, clash)
    if changes.get("retired") and not o.retired and (busy := request.app.state.scheduling.open_requests_of(o.id)):
        raise HTTPException(409, f"phương tiện còn yêu cầu bay đang chờ hoặc đã xếp ({', '.join(busy)}); huỷ các yêu cầu này trước")
    for k, v in changes.items():
        setattr(o, k, v)
    if "flight_mgmt_device_id" in changes and changes["flight_mgmt_device_id"] != before["flight_mgmt_device_id"]:
        o.flight_mgmt_device_verified = False  # đổi thiết bị: phải xác nhận lại
    s.commit()
    _audit(request, p, "registry.aircraft.update", o, before, dump(o))
    _dossier_changed(request, p, aircraft_id=o.id)
    return dump(o)


# --- Giấy tờ ----------------------------------------------------------------------------------------------------------

class PermitScope(BaseModel):
    """Phạm vi ghi trên giấy phép bay: bay khu vực ngoài hành lang phải nằm trong phạm vi này."""
    area: dict = Field(description="GeoJSON Polygon WGS84: vùng được phép bay")
    floor_m: float | None = Field(default=None, ge=0, description="Sàn, mét so với mặt đất")
    ceiling_m: float = Field(gt=0, description="Trần, mét so với mặt đất")
    hours: tuple[str, str] | None = Field(default=None, description="Giờ được bay trong ngày, giờ Việt Nam, ví dụ [\"06:00\", \"17:00\"]")

    @model_validator(mode="after")
    def _valid(self):
        from b1 import geo
        g = self.area
        if g.get("type") != "Polygon" or not g.get("coordinates") or len(g["coordinates"]) != 1:
            raise ValueError("area phải là GeoJSON Polygon một vòng ngoài")
        pts = geo.open_ring(g["coordinates"][0])
        if len(pts) < 3 or geo.ring_self_intersects(pts):
            raise ValueError("area: đa giác không hợp lệ")
        if self.floor_m is not None and self.floor_m >= self.ceiling_m:
            raise ValueError("trần phải cao hơn sàn")
        if self.hours is not None:
            try:
                a, b = (dt.time.fromisoformat(x) for x in self.hours)
            except ValueError:
                raise ValueError("hours dạng [\"HH:MM\", \"HH:MM\"]") from None
            if b <= a:
                raise ValueError("hours: giờ kết thúc phải sau giờ bắt đầu")
        return self


def _scope_dump(sc: PermitScope | None) -> dict | None:
    return None if sc is None else sc.model_dump(exclude_none=True)


class DocumentIn(BaseModel):
    owner_type: Literal["aircraft", "pilot", "customer"]
    owner_id: uuid.UUID
    kind: Literal[DOC_KINDS]  # type: ignore[valid-type]
    number: str = Field(min_length=1, max_length=80)
    valid_from: dt.datetime | None = None
    valid_to: dt.datetime | None = None
    file_ref: str | None = Field(default=None, max_length=300)
    scope: PermitScope | None = Field(default=None, description="Chỉ với giấy phép bay, giấy phép thử nghiệm: phạm vi được phép")


def _doc_problem(kind: str, owner_type: str, valid_from: dt.datetime | None, valid_to: dt.datetime | None) -> str | None:
    """Giấy tờ chắc chắn không dùng được: sai chủ, ngày ngược, đã hết hạn. Kiểm khi nộp và khi xác nhận."""
    owner_names = {"aircraft": "phương tiện", "pilot": "người điều khiển", "customer": "khách hàng"}
    if owner_type not in DOC_OWNERS[kind]:
        return f"{DOC_KIND_NAMES[kind]} phải là giấy tờ của {' hoặc '.join(owner_names[x] for x in DOC_OWNERS[kind])}, không phải của {owner_names[owner_type]}"
    aware = [x if x is None or x.tzinfo else x.replace(tzinfo=dt.timezone.utc) for x in (valid_from, valid_to)]
    if aware[0] and aware[1] and aware[1] <= aware[0]:
        return "ngày hết hiệu lực phải sau ngày bắt đầu hiệu lực"
    if aware[1] and aware[1] < dt.datetime.now(dt.timezone.utc):
        return f"giấy tờ đã hết hiệu lực từ {aware[1].astimezone(VN):%d/%m/%Y}"
    return None


class VerifyIn(BaseModel):
    decision: Literal["verified", "rejected"]
    note: str | None = Field(default=None, max_length=500)
    scope: PermitScope | None = Field(default=None, description="Cán bộ ghi hoặc sửa phạm vi theo bản giấy phép khi xác nhận")


def _owner_customer(s: Session, owner_type: str, owner_id: uuid.UUID) -> uuid.UUID:
    model = {"aircraft": Aircraft, "pilot": Pilot, "customer": Customer}[owner_type]
    o = _get(s, model, owner_id)
    return o.id if owner_type == "customer" else o.customer_id


@router.post("/documents", status_code=201)
def submit_document(body: DocumentIn, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN)),
                    s: Session = Depends(get_session)) -> dict:
    cid = _owner_customer(s, body.owner_type, body.owner_id)
    check_own(request, p, cid, write=True)
    _require_my_customer(request, p, write=True)
    if problem := _doc_problem(body.kind, body.owner_type, body.valid_from, body.valid_to):
        raise HTTPException(422, problem)
    if body.scope is not None and body.kind not in ("flight_permit", "test_permit"):
        raise HTTPException(422, "chỉ giấy phép bay, giấy phép thử nghiệm mới ghi phạm vi")
    d = Document(customer_id=cid, status="submitted", **body.model_dump(exclude={"scope"}), scope=_scope_dump(body.scope))
    s.add(d)
    s.commit()
    _audit(request, p, "registry.document.submit", d, after=dump(d))
    return dump(d)


@router.get("/documents")
def list_documents(request: Request, customer_id: uuid.UUID | None = None, status: str | None = None,
                   p: Principal = Depends(require(*OWN_OR_ALL)), s: Session = Depends(get_session)) -> dict:
    if not has(p, Perm.FLIGHT_READ_ALL):
        customer_id = _require_my_customer(request, p).id
    q = select(Document)
    if customer_id:
        q = q.where(Document.customer_id == customer_id)
    if status:
        q = q.where(Document.status == status)
    return {"items": [dump(o) for o in s.scalars(q.order_by(Document.created_at)).all()]}


@router.post("/documents/{document_id}/verify")
def verify_document(document_id: uuid.UUID, body: VerifyIn, request: Request,
                    p: Principal = Depends(require(Perm.REGISTRY_VERIFY)), s: Session = Depends(get_session)) -> dict:
    d = _get(s, Document, document_id)
    before = dump(d)
    if body.decision == "rejected" and before["status"] == "verified" and len((body.note or "").strip()) < 3:
        raise HTTPException(422, "ghi lý do rút lại xác nhận, khách hàng đọc được")
    if body.decision == "verified":
        if problem := _doc_problem(d.kind, d.owner_type, d.valid_from, d.valid_to):
            raise HTTPException(409, f"không xác nhận được: {problem}")
        if d.kind in ("registration_certificate", "temporary_registration"):
            twin = s.scalar(select(Document).where(Document.id != d.id, Document.status == "verified", Document.kind == d.kind,
                                                   Document.owner_id != d.owner_id, func.upper(func.regexp_replace(Document.number, r"\s", "", "g"))
                                                   == norm_id(d.number)).limit(1))
            if twin:
                other = s.get(Aircraft, twin.owner_id)
                raise HTTPException(409, f"số {d.number} đã xác nhận cho phương tiện {other.uas_id if other else twin.owner_id}; "
                                         "mỗi giấy đăng ký chỉ của một máy, từ chối giấy sai trước")
    d.status, d.note = body.decision, body.note
    if body.scope is not None:
        if d.kind not in ("flight_permit", "test_permit"):
            raise HTTPException(422, "chỉ giấy phép bay, giấy phép thử nghiệm mới ghi phạm vi")
        d.scope = _scope_dump(body.scope)
    d.verified_by, d.verified_via, d.verified_at = p.user_id, "manual", dt.datetime.now(dt.timezone.utc)
    s.commit()
    _audit(request, p, "registry.document.verify", d, before, dump(d))
    if d.status == "rejected":
        name = DOC_KIND_NAMES[d.kind]
        revoked = before["status"] == "verified"
        request.app.state.notify.notify(d.customer_id, "document_rejected", f"{name} số {d.number} bị {'rút lại xác nhận' if revoked else 'từ chối'}",
                                        (f"Lý do: {d.note}. " if d.note else "") + "Sửa theo lý do rồi nộp lại ở mục Giấy tờ.")
    _dossier_changed(request, p, **{f"{d.owner_type}_id": d.owner_id})
    return dump(d)


@router.post("/aircraft/{aircraft_id}/verify-device")
def verify_device(aircraft_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.REGISTRY_VERIFY)),
                  s: Session = Depends(get_session)) -> dict:
    o = _get(s, Aircraft, aircraft_id)
    if not o.flight_mgmt_device_id:
        raise HTTPException(409, "phương tiện chưa khai thiết bị quản lý hoạt động bay")
    if other := _device_owner(s, o.flight_mgmt_device_id, o.id):
        raise HTTPException(409, f"thiết bị {o.flight_mgmt_device_id} đã xác nhận cho phương tiện {other}; rút xác nhận ở máy đó trước, "
                                 "hoặc yêu cầu khách khai đúng mã")
    before = dump(o)
    o.flight_mgmt_device_verified = True
    s.commit()
    _audit(request, p, "registry.aircraft.verify_device", o, before, dump(o), detail={"via": "manual"})
    _dossier_changed(request, p, aircraft_id=o.id)
    return dump(o)


class NoteIn(BaseModel):
    note: str = Field(min_length=3, max_length=300, description="Lý do")


@router.post("/aircraft/{aircraft_id}/unverify-device")
def unverify_device(aircraft_id: uuid.UUID, body: NoteIn, request: Request, p: Principal = Depends(require(Perm.REGISTRY_VERIFY)),
                    s: Session = Depends(get_session)) -> dict:
    """Rút lại xác nhận thiết bị đã xác nhận nhầm; khách được báo kèm lý do, chuyến đã xếp thành chuyến thiếu hồ sơ."""
    o = _get(s, Aircraft, aircraft_id)
    if not o.flight_mgmt_device_verified:
        raise HTTPException(409, "thiết bị chưa được xác nhận")
    before = dump(o)
    o.flight_mgmt_device_verified = False
    s.commit()
    _audit(request, p, "registry.aircraft.unverify_device", o, before, dump(o), detail={"note": body.note})
    request.app.state.notify.notify(o.customer_id, "device_unverified", f"Thiết bị quản lý hoạt động bay của {o.uas_id} bị rút lại xác nhận",
                                    f"Lý do: {body.note}. Kiểm lại mã thiết bị {o.flight_mgmt_device_id} ở mục Phương tiện bay.")
    _dossier_changed(request, p, aircraft_id=o.id)
    return dump(o)


@router.post("/aircraft/{aircraft_id}/verify-registration")
def verify_registration(aircraft_id: uuid.UUID, request: Request,
                        p: Principal = Depends(require(Perm.REQUEST_OWN, Perm.REGISTRY_VERIFY)),
                        s: Session = Depends(get_session)) -> dict:
    """Tra số đăng ký Việt Nam qua mô-đun I-02. Khớp sê-ri và còn hiệu lực thì tạo giấy chứng nhận đăng ký đã xác nhận."""
    o = _get(s, Aircraft, aircraft_id)
    if not has(p, Perm.REGISTRY_VERIFY):
        check_own(request, p, o.customer_id, write=True)
    if not o.vn_registration_no:
        raise HTTPException(409, "phương tiện chưa khai số đăng ký Việt Nam")
    conn = request.app.state.i02
    try:
        rec = conn.lookup(o.vn_registration_no)
    except NotAvailable as e:
        raise HTTPException(503, str(e))
    problems = []
    if rec is None:
        problems.append("không có trong hệ thống đăng ký")
    else:
        if rec.uas_serial != o.uas_id:
            problems.append("số sê-ri không khớp UAS ID")
        if rec.status != "valid":
            problems.append(f"trạng thái đăng ký: {rec.status}")
    detail = {"connector": conn.name, "registration_no": o.vn_registration_no, "record": rec and rec.model_dump(mode="json")}
    if problems:
        _audit(request, p, "registry.aircraft.verify_registration", o, outcome="rejected", detail={**detail, "problems": problems})
        return {"verified": False, "problems": problems}
    d = Document(customer_id=o.customer_id, owner_type="aircraft", owner_id=o.id, kind="registration_certificate",
                 number=rec.registration_no, valid_from=rec.valid_from, valid_to=rec.valid_to, status="verified",
                 verified_via="I-02", verified_at=dt.datetime.now(dt.timezone.utc), note=conn.name)
    s.add(d)
    before = dump(o)
    if rec.flight_mgmt_device_id and rec.flight_mgmt_device_id == o.flight_mgmt_device_id \
            and not _device_owner(s, o.flight_mgmt_device_id, o.id):
        o.flight_mgmt_device_verified = True
    s.commit()
    _audit(request, p, "registry.aircraft.verify_registration", o, before, dump(o), detail={**detail, "document_id": str(d.id)})
    _dossier_changed(request, p, aircraft_id=o.id)
    return {"verified": True, "document": dump(d), "flight_mgmt_device_verified": o.flight_mgmt_device_verified}


# --- CT-1…8 -----------------------------------------------------------------------------------------------------------

class ConformanceIn(BaseModel):
    test: Literal[CT_TESTS]  # type: ignore[valid-type]
    passed: bool
    tested_at: dt.datetime
    measured: dict | None = None
    report_ref: str | None = Field(default=None, max_length=300)

    _when = field_validator("tested_at")(lambda v: _tested_at(v))


def _tested_at(v: dt.datetime) -> dt.datetime:
    v = v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)
    now = dt.datetime.now(dt.timezone.utc)
    if v > now + dt.timedelta(minutes=5):
        raise ValueError("thời điểm thử không được ở tương lai")
    if v < now - dt.timedelta(days=365):
        raise ValueError("thời điểm thử quá 12 tháng: kết quả đã hết hiệu lực, không cần ghi")
    return v


class CtItem(BaseModel):
    test: Literal[CT_TESTS]  # type: ignore[valid-type]
    passed: bool


class ConformanceBatch(BaseModel):
    """Một biên bản ghi nhiều bài. Kỹ thuật viên ghi tay phải có số biên bản."""
    tested_at: dt.datetime
    report_ref: str = Field(max_length=300)
    measured: dict | None = None
    results: list[CtItem] = Field(min_length=1, max_length=8)

    _when = field_validator("tested_at")(lambda v: _tested_at(v))

    @model_validator(mode="after")
    def _valid(self):
        self.report_ref = self.report_ref.strip()
        if len(self.report_ref) < 3:
            raise ValueError("nhập số biên bản")
        if len({x.test for x in self.results}) != len(self.results):
            raise ValueError("một bài chỉ ghi một lần trong một biên bản")
        return self


@router.post("/aircraft/{aircraft_id}/conformance/batch", status_code=201)
def record_conformance_batch(aircraft_id: uuid.UUID, body: ConformanceBatch, request: Request,
                             p: Principal = Depends(require(Perm.CONFORMANCE_RECORD)), s: Session = Depends(get_session)) -> dict:
    """Ghi nhiều bài CT của một biên bản trong một lần; báo khách một lần sau khi ghi đủ."""
    o = _get(s, Aircraft, aircraft_id)
    rows = [ConformanceResult(aircraft_id=o.id, test=x.test, passed=x.passed, tested_at=body.tested_at,
                              valid_until=body.tested_at + dt.timedelta(days=365), measured=body.measured, report_ref=body.report_ref,
                              config_ref=o.config_ref, recorded_by=p.user_id) for x in body.results]
    s.add_all(rows)
    s.commit()
    for r in rows:
        _audit(request, p, "registry.conformance.record", r, after=dump(r))
    _dossier_changed(request, p, aircraft_id=o.id)
    return {"items": [dump(r) for r in rows]}


@router.post("/conformance/{result_id}/void")
def void_conformance(result_id: uuid.UUID, body: NoteIn, request: Request, p: Principal = Depends(require(Perm.CONFORMANCE_RECORD)),
                     s: Session = Depends(get_session)) -> dict:
    """Đính chính lần ghi nhầm: đánh dấu bỏ kèm lý do, giữ trong lịch sử; hồ sơ tính theo lần ghi hợp lệ gần nhất còn lại."""
    r = _get(s, ConformanceResult, result_id)
    if r.voided_at is not None:
        raise HTTPException(409, "lần ghi này đã được đính chính")
    before = dump(r)
    r.voided_at, r.void_note = dt.datetime.now(dt.timezone.utc), body.note
    s.commit()
    _audit(request, p, "registry.conformance.void", r, before, dump(r))
    _dossier_changed(request, p, aircraft_id=r.aircraft_id)
    return dump(r)


@router.post("/aircraft/{aircraft_id}/conformance", status_code=201)
def record_conformance(aircraft_id: uuid.UUID, body: ConformanceIn, request: Request,
                       p: Principal = Depends(require(Perm.CONFORMANCE_RECORD)), s: Session = Depends(get_session)) -> dict:
    """Biên bản có hiệu lực 12 tháng hoặc đến khi đổi phương tiện, phần mềm bay tự động hay cấu hình vô tuyến."""
    o = _get(s, Aircraft, aircraft_id)
    r = ConformanceResult(aircraft_id=o.id, test=body.test, passed=body.passed, tested_at=body.tested_at,
                          valid_until=body.tested_at + dt.timedelta(days=365), measured=body.measured,
                          report_ref=body.report_ref, config_ref=o.config_ref, recorded_by=p.user_id)
    s.add(r)
    s.commit()
    _audit(request, p, "registry.conformance.record", r, after=dump(r))
    _dossier_changed(request, p, aircraft_id=o.id)
    return dump(r)


@router.get("/aircraft/{aircraft_id}/conformance")
def list_conformance(aircraft_id: uuid.UUID, request: Request, include_voided: bool = False, p: Principal = Depends(require(*OWN_OR_ALL)),
                     s: Session = Depends(get_session)) -> dict:
    """Kết quả CT-1…8 đã ghi của phương tiện, mới nhất trước: dòng đầu tiên của mỗi bài là kết quả đang tính vào hồ sơ.
    `include_voided=true` kèm cả lần ghi đã đính chính (có `voided_at`)."""
    o = _get(s, Aircraft, aircraft_id)
    check_own(request, p, o.customer_id)
    q = select(ConformanceResult).where(ConformanceResult.aircraft_id == o.id)
    if not include_voided:
        q = q.where(ConformanceResult.voided_at.is_(None))
    rows = s.scalars(q.order_by(*latest_ct_first())).all()
    return {"items": [dump(r) for r in rows]}


@router.get("/eligibility")
def eligibility(aircraft_id: uuid.UUID, pilot_id: uuid.UUID, start: dt.datetime, end: dt.datetime, request: Request,
                bvlos: bool = True, stage: Literal["request", "final"] = "request",
                p: Principal = Depends(require(*OWN_OR_ALL)), s: Session = Depends(get_session)) -> dict:
    """Xem trước điều kiện hồ sơ cho một khung bay. Việc chặn và ghi lý do do dịch vụ xếp lịch làm."""
    o = _get(s, Aircraft, aircraft_id)
    check_own(request, p, o.customer_id)
    return request.app.state.registry.eligibility(aircraft_id, pilot_id, start, end, bvlos, stage).as_dict()
