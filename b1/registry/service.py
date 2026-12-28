"""Kiểm điều kiện hồ sơ trước khi xếp lịch (F-01; Đặc tả Mục 4.3 "Điều kiện chặn"). Giao diện cho dịch vụ xếp lịch.

Mỗi điều kiện thiếu trả về một mã quy tắc để xếp lịch ghi lý do chặn (AT-01). Chỉ giấy tờ đã được xác nhận
(thủ công hoặc qua I-02) mới được tính.
"""
from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from b1.registry.models import CT_TESTS, Aircraft, ConformanceResult, Customer, Document, Pilot

VN = dt.timezone(dt.timedelta(hours=7))
MTOW_LICENCE_KG = 2.0  # người điều khiển cần giấy phép khi bay ngoài tầm nhìn hoặc phương tiện từ 2 kg

RULES = {
    "OWNERSHIP": "Phương tiện, người điều khiển phải thuộc khách hàng đang hoạt động",
    "REGISTRATION": "Thiếu Giấy chứng nhận đăng ký hoặc đăng ký tạm thời còn hiệu lực",
    "TECHNICAL_STATUS": "Phương tiện đang thử nghiệm thiếu Giấy xác nhận tình trạng kỹ thuật còn hiệu lực",
    "PILOT_LICENCE": "Người điều khiển thiếu giấy phép (bay ngoài tầm nhìn hoặc phương tiện từ 2 kg)",
    "FLIGHT_MGMT_DEVICE": "Thiếu thiết bị quản lý hoạt động bay đã được xác nhận",
    "PERMIT": "Thiếu giấy phép thử nghiệm hoặc phép bay còn hiệu lực",
    "CONFORMANCE": "Chưa đạt đủ CT-1…CT-8 còn hiệu lực với cấu hình hiện tại",
    "INSURANCE": "Thiếu bảo hiểm còn hiệu lực (kiểm lại tại T − 3 ngày làm việc)",
    "PERMIT_SCOPE": "Vùng, trần hoặc giờ bay khu vực không khớp phạm vi ghi trên giấy phép bay còn hiệu lực",
}


def norm_id(v: str | None) -> str | None:
    """Mã định danh (phương tiện, người điều khiển): bỏ mọi dấu cách, viết hoa, để nhận ra cùng một máy, cùng một người."""
    return "".join(v.split()).upper() if v is not None else None


@dataclass
class Missing:
    rule: str
    detail: str

    def as_dict(self) -> dict:
        return {"rule": self.rule, "message": RULES[self.rule], "detail": self.detail}


CUSTOMER_SUSPENDED = "khách hàng đang bị tạm ngừng"


@dataclass
class Eligibility:
    missing: list[Missing] = field(default_factory=list)

    @property
    def eligible(self) -> bool:
        return not self.missing

    def as_dict(self) -> dict:
        return {"eligible": self.eligible, "missing": [m.as_dict() for m in self.missing]}


def _covers(d: Document, start: dt.datetime, end: dt.datetime) -> bool:
    return (d.valid_from is None or d.valid_from <= start) and (d.valid_to is None or d.valid_to >= end)


def latest_ct_first() -> tuple:
    """Thứ tự kết quả CT, mới nhất trước: theo phút thử, cùng phút thì lần ghi sau thắng. Màn hình và kiểm hồ sơ dùng chung quy
    tắc này (giờ thử nhập tay chỉ tới phút, nên ghi "Không đạt" rồi "Đạt" trong một phút phải phân biệt bằng giờ ghi)."""
    return func.date_trunc("minute", ConformanceResult.tested_at).desc(), ConformanceResult.created_at.desc()


class RegistryService:
    def __init__(self, sm: sessionmaker[Session]):
        self.sm = sm

    def customer_of_org(self, org_id: uuid.UUID | None) -> Customer | None:
        if org_id is None:
            return None
        with self.sm() as s:
            return s.scalar(select(Customer).where(Customer.org_id == org_id))

    def flight_card(self, customer_id: uuid.UUID | None, uas_id: str | None) -> dict:
        """Thông tin nhà khai thác và phương tiện đưa vào gói kích hoạt khối."""
        with self.sm() as s:
            c = s.get(Customer, customer_id) if customer_id else None
            a = s.scalars(select(Aircraft).where(Aircraft.uas_id == uas_id)).first() if uas_id else None
            return {"operator": c.name if c else None, "vn_registration_no": a.vn_registration_no if a else None,
                    "model": a.model if a else None, "mtow_kg": a.mtow_kg if a else None}

    def permits(self, aircraft_id: uuid.UUID, start: dt.datetime, end: dt.datetime) -> list[dict]:
        """Giấy phép bay, giấy phép thử nghiệm đã xác nhận còn hiệu lực trọn [start, end] của phương tiện hoặc khách hàng sở hữu."""
        with self.sm() as s:
            ac = s.get(Aircraft, aircraft_id)
            if ac is None:
                return []
            docs = s.scalars(select(Document).where(
                Document.status == "verified", Document.kind.in_(("flight_permit", "test_permit")),
                or_((Document.owner_type == "aircraft") & (Document.owner_id == ac.id),
                    (Document.owner_type == "customer") & (Document.owner_id == ac.customer_id)))).all()
            return [{"id": d.id, "kind": d.kind, "number": d.number, "valid_from": d.valid_from, "valid_to": d.valid_to,
                     "scope": d.scope} for d in docs if _covers(d, start, end)]

    def eligibility(self, aircraft_id: uuid.UUID, pilot_id: uuid.UUID, start: dt.datetime, end: dt.datetime,
                    bvlos: bool, stage: str = "request") -> Eligibility:
        """stage = request (khi nhận yêu cầu, khi xếp lịch) | final (xác nhận lần cuối T − 3: thêm bảo hiểm)."""
        out = Eligibility()
        with self.sm() as s:
            ac, pi = s.get(Aircraft, aircraft_id), s.get(Pilot, pilot_id)
            cu = s.get(Customer, ac.customer_id) if ac else None
            if ac and pi and cu and pi.customer_id == ac.customer_id and cu.status != "active":
                out.missing.append(Missing("OWNERSHIP", CUSTOMER_SUSPENDED))
                return out
            if not ac or not pi or not cu or pi.customer_id != ac.customer_id:
                out.missing.append(Missing("OWNERSHIP", "phương tiện/người điều khiển không hợp lệ"))
                return out

            if ac.retired:
                out.missing.append(Missing("OWNERSHIP", f"phương tiện {ac.uas_id} đã ngừng dùng"))
                return out

            docs = s.scalars(select(Document).where(
                Document.status == "verified",
                or_((Document.owner_type == "aircraft") & (Document.owner_id == ac.id),
                    (Document.owner_type == "pilot") & (Document.owner_id == pi.id),
                    (Document.owner_type == "customer") & (Document.owner_id == cu.id)))).all()

            def has(kinds: tuple[str, ...], owner_types: tuple[str, ...]) -> bool:
                return any(d.kind in kinds and d.owner_type in owner_types and _covers(d, start, end) for d in docs)

            if not has(("registration_certificate", "temporary_registration"), ("aircraft",)):
                out.missing.append(Missing("REGISTRATION", ac.uas_id))
            if ac.in_testing and not has(("technical_status_certificate",), ("aircraft",)):
                out.missing.append(Missing("TECHNICAL_STATUS", ac.uas_id))
            if (bvlos or ac.mtow_kg >= MTOW_LICENCE_KG) and not has(("pilot_licence",), ("pilot",)):
                out.missing.append(Missing("PILOT_LICENCE", pi.full_name))
            if not (ac.flight_mgmt_device_id and ac.flight_mgmt_device_verified):
                out.missing.append(Missing("FLIGHT_MGMT_DEVICE", ac.uas_id))
            if not has(("test_permit", "flight_permit"), ("aircraft", "customer")):
                out.missing.append(Missing("PERMIT", ac.uas_id))

            results = s.scalars(select(ConformanceResult).where(ConformanceResult.aircraft_id == ac.id, ConformanceResult.voided_at.is_(None))
                                .order_by(*latest_ct_first())).all()
            latest: dict[str, ConformanceResult] = {}
            for r in results:
                latest.setdefault(r.test, r)  # lần thử mới nhất của mỗi bài
            bad: dict[str, list[str]] = {}  # vì sao chưa tính -> các bài
            for t in CT_TESTS:
                r = latest.get(t)
                if r is None:
                    bad.setdefault("chưa có kết quả", []).append(t)
                elif not r.passed:
                    bad.setdefault("không đạt", []).append(t)
                elif r.config_ref != ac.config_ref:
                    bad.setdefault("thử với cấu hình cũ", []).append(t)
                elif r.valid_until < end:
                    bad.setdefault(f"hết hạn {r.valid_until.astimezone(VN):%d/%m/%Y}, trước khi bay xong", []).append(t)
            if bad:
                out.missing.append(Missing("CONFORMANCE", "; ".join(f"{', '.join(ts)} {why}" for why, ts in bad.items())))
            if stage == "final" and not has(("insurance",), ("aircraft", "customer")):
                out.missing.append(Missing("INSURANCE", cu.name))
        return out

    def exemptions(self, aircraft_id: uuid.UUID, bvlos: bool) -> list[str]:
        """Giấy tờ được miễn chỉ vì khách tự khai như vậy: Trưởng bộ phận cần đối chiếu máy thật trước khi duyệt."""
        with self.sm() as s:
            a = s.get(Aircraft, aircraft_id)
            if a is None:
                return []
            out = []
            if not a.in_testing:
                out.append("khách khai phương tiện không trong giai đoạn thử nghiệm: không đòi Giấy xác nhận tình trạng kỹ thuật")
            if not bvlos and a.mtow_kg < MTOW_LICENCE_KG:
                out.append(f"khách khai {a.mtow_kg:g} kg và bay trong tầm nhìn: không đòi giấy phép người điều khiển")
            return out

    def aircraft(self, aircraft_id: uuid.UUID) -> dict | None:
        with self.sm() as s:
            a = s.get(Aircraft, aircraft_id)
            return None if a is None else {"id": a.id, "customer_id": a.customer_id, "uas_id": a.uas_id,
                                           "config_ref": a.config_ref, "max_speed_ms": a.max_speed_ms, "mtow_kg": a.mtow_kg}

    def rid_identity(self, uas_id: str | None) -> dict | None:
        """Định danh công bố qua Network Remote ID (Đặc tả Mục 5.1): số đăng ký Việt Nam (kiểu registration_id của F3411) và mã
        định danh thống nhất của khách hàng làm Operator ID. None khi không có phương tiện."""
        if not uas_id:
            return None
        with self.sm() as s:
            row = s.execute(select(Aircraft.vn_registration_no, Customer.unified_id).join(Customer, Customer.id == Aircraft.customer_id)
                            .where(Aircraft.uas_id == uas_id)).first()
            return None if row is None else {"registration_id": row[0], "operator_id": row[1]}

    def weather_limits_for_uas(self, uas_id: str) -> dict | None:
        """Giới hạn thời tiết phương tiện đã khai (Mục 7.1), theo UAS ID; None khi chưa khai hoặc không có phương tiện."""
        with self.sm() as s:
            return s.scalar(select(Aircraft.weather_limits).where(Aircraft.uas_id == uas_id))

    def record_conformance(self, aircraft_id: uuid.UUID, test: str, passed: bool, tested_at: dt.datetime, measured: dict,
                           report_ref: str | None, recorded_by: uuid.UUID | None) -> uuid.UUID:
        """Ghi kết quả CT chính thức từ phiên kiểm tra do Kỹ thuật viên bay thử mở (hiệu lực 12 tháng)."""
        if test not in CT_TESTS:
            raise ValueError(test)
        with self.sm() as s:
            a = s.get(Aircraft, aircraft_id)
            r = ConformanceResult(aircraft_id=aircraft_id, test=test, passed=passed, tested_at=tested_at,
                                  valid_until=tested_at + dt.timedelta(days=365), measured=measured, report_ref=report_ref,
                                  config_ref=a.config_ref, recorded_by=recorded_by)
            s.add(r)
            s.commit()
            return r.id
