"""Giao diện của dịch vụ chuyến bay cho dịch vụ khác (xếp lịch tạo, huỷ chuyến)."""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from b1.operations.models import Clearance, DutyShift, Flight


class OperationsService:
    def __init__(self, sm: sessionmaker[Session]):
        self.sm = sm

    def create_flight(self, *, request_ref: str, uas_id: str, customer_id: uuid.UUID, starts_at: dt.datetime,
                      ends_at: dt.datetime, block_ids: list[str], bvlos: bool) -> uuid.UUID:
        with self.sm() as s:
            f = Flight(request_ref=request_ref, uas_id=uas_id, customer_id=customer_id, starts_at=starts_at,
                       ends_at=ends_at, block_ids=block_ids, bvlos=bvlos)
            s.add(f)
            s.commit()
            return f.id

    def cancel_flight(self, flight_id: uuid.UUID, from_states: tuple[str, ...] = ("scheduled",)) -> str:
        with self.sm() as s:
            f = s.get(Flight, flight_id, with_for_update=True)
            if f is None:
                return "missing"
            if f.state in from_states:
                f.state = "cancelled"
                f.version += 1
                s.commit()
            return f.state

    def flights_between(self, start: dt.datetime, end: dt.datetime, states: tuple[str, ...] = ("scheduled",)) -> list[dict]:
        with self.sm() as s:
            q = select(Flight).where(Flight.starts_at < end, Flight.ends_at > start, Flight.state.in_(states)).order_by(Flight.starts_at)
            return [{"flight_id": str(f.id), "queue_no": f.request_ref, "uas_id": f.uas_id, "customer_id": str(f.customer_id),
                     "starts_at": f.starts_at.isoformat(), "ends_at": f.ends_at.isoformat(), "block_ids": f.block_ids or [],
                     "bvlos": bool(f.bvlos), "state": f.state} for f in s.scalars(q)]

    def busy_in_block(self, block_id: str, start: dt.datetime, end: dt.datetime) -> list[uuid.UUID]:
        """Chuyến đã cho phép cất cánh hoặc đang bay trong khối và khung giờ (không được đóng khối khi còn chuyến này)."""
        with self.sm() as s:
            q = select(Flight).where(Flight.starts_at < end, Flight.ends_at > start, Flight.state.in_(("cleared", "airborne")))
            return [f.id for f in s.scalars(q) if block_id in (f.block_ids or [])]

    def on_duty(self, user_id: uuid.UUID, role: str, at: dt.datetime) -> bool:
        with self.sm() as s:
            return s.scalar(select(DutyShift.id).where(DutyShift.user_id == user_id, DutyShift.role == role,
                                                      DutyShift.cancelled.is_(False), DutyShift.starts_at <= at,
                                                      DutyShift.ends_at > at).limit(1)) is not None

    def flight(self, flight_id: uuid.UUID) -> dict | None:
        with self.sm() as s:
            f = s.get(Flight, flight_id)
            if f is None:
                return None
            return {"id": f.id, "request_ref": f.request_ref, "uas_id": f.uas_id, "customer_id": f.customer_id,
                    "starts_at": f.starts_at, "ends_at": f.ends_at, "block_ids": f.block_ids or [], "bvlos": bool(f.bvlos),
                    "state": f.state}

    def clearance(self, flight_id: uuid.UUID) -> dict | None:
        """Bản ghi cho phép cất cánh mới nhất của chuyến (để đưa vào hồ sơ chuyến bay)."""
        with self.sm() as s:
            c = s.scalar(select(Clearance).where(Clearance.flight_id == flight_id).order_by(Clearance.signed_at.desc()).limit(1))
            if c is None:
                return None
            return {"id": str(c.id), "record": c.record, "sha256": c.record_sha256, "signature": c.signature, "signed_at": c.signed_at,
                    "revoked_at": c.revoked_at, "revoked_reason": c.revoked_reason}

    def transition(self, flight_id: uuid.UUID, from_states: tuple[str, ...], to: str) -> bool:
        """Đổi trạng thái chuyến khi telemetry cho thấy cất cánh (armed) hoặc hạ cánh. Trả False nếu không ở trạng thái nguồn."""
        with self.sm() as s:
            f = s.get(Flight, flight_id, with_for_update=True)
            if f is None or f.state not in from_states:
                return False
            f.state = to
            f.version += 1
            s.commit()
            return True

    def in_states(self, states: tuple[str, ...]) -> list[dict]:
        with self.sm() as s:
            return [{"id": f.id, "uas_id": f.uas_id, "state": f.state, "block_ids": f.block_ids or [], "request_ref": f.request_ref,
                     "customer_id": f.customer_id, "starts_at": f.starts_at, "ends_at": f.ends_at}
                    for f in s.scalars(select(Flight).where(Flight.state.in_(states)))]

    def affected(self, block_ids: list[str] | None, start: dt.datetime, end: dt.datetime, states: tuple[str, ...]) -> list[dict]:
        """Chuyến ở các trạng thái `states` có khung giờ giao [start, end) và dùng ít nhất một khối trong `block_ids`
        (None = toàn hành lang)."""
        with self.sm() as s:
            q = select(Flight).where(Flight.state.in_(states), Flight.starts_at < end, Flight.ends_at > start)
            out = []
            for f in s.scalars(q):
                if block_ids is None or set(block_ids) & set(f.block_ids or []):
                    out.append({"id": f.id, "uas_id": f.uas_id, "state": f.state, "block_ids": f.block_ids or [],
                                "request_ref": f.request_ref, "customer_id": f.customer_id, "starts_at": f.starts_at,
                                "ends_at": f.ends_at})
            return out

    def suspend(self, flight_ids: list[uuid.UUID]) -> list[uuid.UUID]:
        """Rút lại cho phép cất cánh (lệnh dừng khối, hành lang) với chuyến chưa bay."""
        done = []
        with self.sm() as s:
            for fid in flight_ids:
                f = s.get(Flight, fid, with_for_update=True)
                if f is not None and f.state == "cleared":
                    f.state, f.version = "suspended", f.version + 1
                    done.append(fid)
            s.commit()
        return done

    def unsuspend(self, flight_ids: list[uuid.UUID], why: str) -> list[uuid.UUID]:
        """Mở lại khối: chuyến bị rút cho phép về scheduled, bản ghi cho phép cũ bị thu hồi, phải cho phép cất cánh lại."""
        done = []
        now = dt.datetime.now(dt.timezone.utc)
        with self.sm() as s:
            for fid in flight_ids:
                f = s.get(Flight, fid, with_for_update=True)
                if f is None or f.state != "suspended":
                    continue
                f.state, f.version, f.takeoff_cleared_by, f.takeoff_cleared_at = "scheduled", f.version + 1, None, None
                for c in s.scalars(select(Clearance).where(Clearance.flight_id == fid, Clearance.revoked_at.is_(None))):
                    c.revoked_at, c.revoked_reason = now, why[:300]
                done.append(fid)
            s.commit()
        return done

    # ---------- số liệu theo kỳ (F-09) ----------

    def period_stats(self, since: dt.datetime, until: dt.datetime) -> dict:
        """Chuyến bay có giờ bắt đầu trong kỳ theo trạng thái; cho phép cất cánh ký trong kỳ, số bị rút."""
        from sqlalchemy import func
        from b1.periodstats import count_by, in_period
        with self.sm() as s:
            by_state = count_by(s, Flight.state, in_period(Flight.starts_at, since, until))
            cl = s.execute(select(func.count(), func.count(Clearance.revoked_at)).where(
                in_period(Clearance.signed_at, since, until))).one()
        return {"flights": sum(by_state.values()), "flights_by_state": by_state, "takeoff_clearances": int(cl[0]),
                "clearances_revoked": int(cl[1])}
