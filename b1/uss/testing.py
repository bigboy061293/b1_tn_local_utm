"""Giao diện kiểm thử lập kế hoạch bay của InterUSS (`flight_planning/v1`) để `uss_qualifier` kiểm USS của B1 theo F3548.

Chỉ bật khi `B1_USS_TEST_INTERFACE=true` (môi trường thử); vận hành thật thì kiểm cấu hình chặn khởi động.

Kế hoạch bay của bộ kiểm thử là vùng tuỳ ý, không phải khối hành lang, nên không đi qua xếp lịch của B1: mỗi kế hoạch là một
ý định bay `kind="test"` gửi thẳng lên DSS bằng cùng các đường mã với chuyến B1 (khoá OVN, kiểm xung đột, đăng ký, thông báo
USS khác, trả lời USS khác hỏi chi tiết). Vòng đồng bộ của chuyến B1 bỏ qua các ý định này.

| Kế hoạch (usage_state, uas_state) | Ý định bay |
|---|---|
| Planned | Accepted |
| InUse, Nominal hoặc NotSpecified | Activated |
| InUse, OffNominal | Nonconforming |
| InUse, Contingent | Contingent |
| Closed | xoá khỏi DSS |
"""
from __future__ import annotations

import datetime as dt
import threading
import uuid

from sqlalchemy import select

from b1.audit.service import SYSTEM
from b1.uss import geom
from b1.uss.dss import DssError
from b1.uss.models import OperationalIntent
from b1.uss.service import OFF_NOMINAL, UssConflict, UssService

API_NAME, API_VERSION = "Flight Planning Automated Testing Interface", "v0.5.0"
STATUS_OF = {"Accepted": "Planned", "Activated": "OkToFly", "Nonconforming": "OffNominal", "Contingent": "OffNominal"}
MAX_AHEAD = dt.timedelta(days=30)   # F3548 OPIN0040: ý định không được kéo dài quá xa trong tương lai


def wanted_state(info: dict) -> str | None:
    usage, uas = info.get("usage_state"), info.get("uas_state")
    if usage == "Closed":
        return None
    if usage == "Planned":
        return "Accepted"
    return {"OffNominal": "Nonconforming", "Contingent": "Contingent"}.get(uas, "Activated")


def _result(result: str, status: str, notes: str = "") -> dict:
    out = {"planning_result": result, "flight_plan_status": status, "includes_advisories": "Unknown"}
    if notes:
        out["notes"] = notes[:2000]
    return out


class FlightPlanningTester:
    def __init__(self, uss: UssService):
        self.uss = uss
        self.lock = threading.Lock()
        self.responses: dict[str, dict] = {}   # request_id -> phản hồi (yêu cầu lặp lại trả lại phản hồi cũ)

    def validate(self, volumes: list[dict], now: dt.datetime) -> str | None:
        if not volumes:
            return "kế hoạch không có vùng bay"
        for v in volumes:
            if not v.get("time_start") or not v.get("time_end"):
                return "vùng bay thiếu thời gian bắt đầu hoặc kết thúc"
            t0, t1 = geom._time(v["time_start"]), geom._time(v["time_end"])
            if t1 <= t0:
                return "thời gian kết thúc không sau thời gian bắt đầu"
            if t1 <= now:
                return "vùng bay đã kết thúc trong quá khứ"
            if t0 > now + MAX_AHEAD:
                return f"vùng bay bắt đầu quá {MAX_AHEAD.days} ngày tới"
            vol = v.get("volume") or {}
            if not (vol.get("outline_polygon") or vol.get("outline_circle")):
                return "vùng bay thiếu đường bao"
            if vol.get("outline_polygon") and len(vol["outline_polygon"].get("vertices") or []) < 3:
                return "đa giác có ít hơn 3 đỉnh"
            lo, hi = vol.get("altitude_lower"), vol.get("altitude_upper")
            if lo and hi and geom._alt(lo, 0) > geom._alt(hi, 0):
                return "độ cao dưới lớn hơn độ cao trên"
        return None

    def upsert(self, plan_id: uuid.UUID, req: dict, now: dt.datetime | None = None) -> dict:
        rid = req.get("request_id")
        with self.lock:
            if rid and rid in self.responses:
                return self.responses[rid]
            out = self._upsert(plan_id, req, now or dt.datetime.now(dt.timezone.utc))
            if rid:
                self.responses[rid] = out
            return out

    def _upsert(self, plan_id: uuid.UUID, req: dict, now: dt.datetime) -> dict:
        plan = req.get("flight_plan") or {}
        info = plan.get("basic_information") or {}
        style = req.get("execution_style", "IfAllowed")
        priority = int((plan.get("astm_f3548_21") or {}).get("priority") or 0)
        want = wanted_state(info)
        u = self.uss
        with u.sm() as s:
            oi = s.scalar(select(OperationalIntent).where(OperationalIntent.flight_id == plan_id, OperationalIntent.kind == "test",
                                                          OperationalIntent.ended_at.is_(None)))
            current = STATUS_OF.get(oi.dss_state, "NotPlanned") if oi is not None and oi.ovn else "NotPlanned"
            if want is None:
                return self._close(s, oi, now) if style != "Hypothetical" else _result("Completed", "Closed")
            vols = info.get("area") or []
            bad = self.validate(vols, now)
            if bad:
                return _result("Rejected", current, bad)
            if oi is not None and oi.ovn and oi.priority != priority:
                return _result("NotSupported", current, "không đổi được độ ưu tiên của ý định đã có")
            off = want in OFF_NOMINAL
            core, offn = vols, []   # vùng người dùng khai là toàn bộ vùng có thể bay, kể cả khi ngoài kế hoạch
            old = oi.volumes if oi is not None and oi.ovn else None
            try:
                if style == "Hypothetical":
                    _, details = u.survey(s, str(oi.id) if oi else "", core + offn, True)
                    hit = [] if off else u.conflicts(core, details, priority, old)
                    if hit:
                        raise UssConflict(hit)
                    return _result("Completed", STATUS_OF[want])
                if oi is None:
                    oi = OperationalIntent(id=uuid.uuid4(), flight_id=plan_id, kind="test", state=want, volumes=core, priority=priority)
                    s.add(oi)
                u._put(s, oi, want, core, offn, check=style != "InReality", old_volumes=old)
                oi.last_error, oi.synced_at = None, now
                s.commit()
                u.audit.record(SYSTEM, "uss.test_flight_plan.upsert", target_type="flight_plan", target_id=plan_id,
                               detail={"id": str(oi.id), "state": oi.dss_state, "style": style})
                return _result("Completed", STATUS_OF[want])
            except UssConflict as e:
                s.rollback()
                return _result("Rejected", current, str(e))
            except (DssError, OSError, ValueError) as e:
                s.rollback()
                return _result("Failed", current, f"lỗi khi gửi DSS: {e}")

    def _close(self, s, oi: OperationalIntent | None, now: dt.datetime) -> dict:
        if oi is None:
            return _result("Completed", "Closed")
        try:
            if oi.ovn:
                res = self.uss.dss.delete_oir(str(oi.id), oi.ovn)
                self.uss._notify(oi, res.get("subscribers", []), deleted=True)
        except DssError as e:
            if e.status != 404:
                return _result("Failed", STATUS_OF.get(oi.dss_state, "NotPlanned"), f"lỗi khi xoá ở DSS: {e}")
        oi.state, oi.dss_state, oi.ended_at = "Ended", "Ended", now
        s.commit()
        return _result("Completed", "Closed")

    def delete(self, plan_id: uuid.UUID) -> dict:
        with self.lock, self.uss.sm() as s:
            oi = s.scalar(select(OperationalIntent).where(OperationalIntent.flight_id == plan_id, OperationalIntent.kind == "test",
                                                          OperationalIntent.ended_at.is_(None)))
            return self._close(s, oi, dt.datetime.now(dt.timezone.utc))

    def clear_area(self, extent: dict) -> dict:
        failed = []
        now = dt.datetime.now(dt.timezone.utc)
        with self.lock, self.uss.sm() as s:
            rows = s.scalars(select(OperationalIntent).where(OperationalIntent.kind == "test", OperationalIntent.ended_at.is_(None))).all()
            for oi in rows:
                if not geom.any_intersect([extent], (oi.volumes or []) + (oi.off_nominal_volumes or [])):
                    continue
                r = self._close(s, oi, now)
                if r["planning_result"] != "Completed":
                    failed.append(f"{oi.id}: {r.get('notes')}")
            self.responses.clear()
        return {"outcome": {"success": not failed, **({"message": "; ".join(failed)[:2000]} if failed else {})}}
