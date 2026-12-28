"""Xếp lịch bay (F-02; Đặc tả B1 v0.1, Mục 4.3).

- Nhận yêu cầu: hồ sơ đầy đủ thì cấp số HL-YYYYMMDD-NNNN kèm thời điểm đến từng giây; chưa đủ thì cấp số tạm, giữ chỗ
  3 ngày làm việc. Mọi lần chặn ghi lý do (bảng block_reason) và nhật ký truy vết (AT-01).
- Kỳ xếp lịch 16:00: kiểm lại hồ sơ, xếp theo thứ tự nhóm ưu tiên → quyền đặt lại → hạng khách hàng → số thứ tự,
  trong giới hạn khối đang mở, 1 chuyến mỗi khối mỗi khung, 2 chuyến đồng thời toàn hành lang.
- Xác nhận lần cuối T − 3 ngày làm việc: kiểm lại hồ sơ kèm bảo hiểm; thiếu thì huỷ khung và ghi lý do.

Chưa làm trong bản này (ghi trong docs/scheduling.md): hạn mức khung hạng C, trần 40% mỗi khách, trần giữ chỗ định kỳ
nhóm 2, ngưỡng vắng mặt và huỷ muộn, nhắc việc T − 7/T − 3/T − 1.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import uuid
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import select, text, true
from sqlalchemy.orm import Session, sessionmaker

from b1.airspace.models import is_area_block
from b1.audit.service import Actor, AuditService
from b1.notify.service import NotifyService
from b1.operations.service import OperationsService
from b1.registry.models import Aircraft, Customer
from b1.registry.service import RegistryService
from b1.scheduling.calendar import TZ, Params, add_workdays, slot_window, sub_workdays
from b1.scheduling.models import BlockReason, FlightRequest, Param, QueueCounter, RequestItem, SchedulingRun

# Khoá tư vấn của PostgreSQL: mỗi lúc chỉ một kỳ xếp lịch, một lượt duyệt, một lượt huỷ hoặc từ chối đọc và ghi chỗ đã chiếm.
# Không có khoá, hai lượt duyệt gửi cùng lúc cùng thấy khung còn trống và cùng xếp.
SCHEDULE_LOCK = 0x42315343


def _lock_schedule(s: Session) -> None:
    """Giữ đến khi giao dịch của `s` kết thúc."""
    s.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SCHEDULE_LOCK})


TIER_RANK = {"A": 0, "B": 1, "C": 2}


class RequestError(ValueError):
    """Yêu cầu sai (khung ngoài cửa sổ đặt chỗ, khối chưa mở...): trả 422, có ghi nhật ký."""


@dataclass
class ItemIn:
    day: dt.date
    slot: int  # -1: bay khu vực, giờ tự khai ở starts_at, ends_at
    starts_at: dt.datetime | None = None
    ends_at: dt.datetime | None = None


def item_label(i) -> str:
    """"khung 2" (hành lang) hoặc "08:00–10:30" (bay khu vực, giờ tự khai)."""
    if i.slot < 0:
        return f"{i.starts_at.astimezone(TZ):%H:%M}–{i.ends_at.astimezone(TZ):%H:%M}"
    return f"khung {i.slot + 1}"


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def order_key(r: FlightRequest, now: dt.datetime) -> tuple:
    rebook = 0 if r.rebook_right_until and r.rebook_right_until > now else 1
    return (r.priority_group, rebook, TIER_RANK.get(r.customer_tier, 9), r.queue_at, r.queue_no)


class SchedulingService:
    def __init__(self, sm: sessionmaker[Session], registry: RegistryService, operations: OperationsService, audit: AuditService,
                 notify: NotifyService | None = None):
        self.sm, self.registry, self.ops, self.audit, self.notify = sm, registry, operations, audit, notify
        # F-08: chế độ phục vụ nhiệm vụ. Hàm (block_ids, start, end) -> mã nhiệm vụ đang chiếm vùng và khung giờ, hoặc None.
        self.mission_conflict = None
        self.segment_lock = None  # Mục 8.4 L2: trả lý do khi khối của yêu cầu đang khoá do mất trạm RIS
        self.weather = None  # dự báo thời tiết: "không bay" chỉ cảnh báo, không chặn xếp lịch (Vu chốt 2026-12-03)
        self.area = None  # b1.area: tách biệt 4 chiều với vùng bay khu vực, tạo khối loại area khi xếp lịch

    def _tell(self, r: FlightRequest, kind: str, title: str, body: str, dedup: str | None = None) -> bool:
        """Trả True nếu là thông báo mới (chưa có cùng `dedup`)."""
        return bool(self.notify) and self.notify.notify(r.customer_id, kind, title, body, ref=r.queue_no, dedup_key=dedup)

    def _weather_warning(self, r: FlightRequest, i: RequestItem) -> dict | None:
        """Dự báo "không bay" cho khung vừa xếp: báo khách hàng và ghi vào kết quả kỳ xếp lịch, vẫn giữ lịch."""
        if self.weather is None:
            return None
        try:
            a = self.weather.assess(r.block_ids, i.starts_at, i.ends_at, uas_id=r.uas_id)
        except Exception:  # noqa: BLE001  thiếu dữ liệu thời tiết không làm hỏng xếp lịch
            return None
        if a.get("decision") != "no_go":
            return None
        why = "; ".join(str(x) for x in a.get("deciding", [])[:3])
        self._tell(r, "weather_warning", f"Cảnh báo thời tiết {i.day} {item_label(i)} ({r.queue_no})",
                   f"Dự báo cho khung giờ đã xếp vượt giới hạn bay ({why}). Lịch vẫn giữ; trước giờ bay B1 kiểm lại thời tiết "
                   "và chỉ cho phép cất cánh khi đạt.", dedup=f"wx:{i.id}")
        return {"decision": a["decision"], "deciding": a.get("deciding", [])[:3]}

    @staticmethod
    def _missing_text(missing) -> str:
        return "; ".join(f"{m.as_dict()['message']} ({m.detail})" for m in missing)

    # --- thông số ---------------------------------------------------------------------------------------------------
    def params(self) -> Params:
        with self.sm() as s:
            return Params.from_overrides({p.key: p.value for p in s.scalars(select(Param)).all()})

    def set_param(self, actor: Actor, key: str, value) -> Params:
        if not hasattr(Params(), key):
            raise RequestError(f"không có thông số {key}")
        with self.sm() as s:
            row = s.get(Param, key)
            before = None if row is None else row.value
            if row is None:
                s.add(Param(key=key, value=value, set_by=actor.id))
            else:
                row.value, row.set_by, row.effective_from = value, actor.id, _now()
            s.commit()
        self.audit.record(actor, "scheduling.param.set", target_type="param", target_id=key, before={"value": before},
                          after={"value": value})
        return self.params()

    # --- số thứ tự --------------------------------------------------------------------------------------------------
    @staticmethod
    def _next_no(s: Session, prefix: str, at: dt.datetime) -> str:
        key = f"{prefix}-{at.astimezone(TZ):%Y%m%d}"
        row = s.get(QueueCounter, key, with_for_update=True)
        if row is None:
            row = QueueCounter(key=key, last=0)
            s.add(row)
            s.flush()
            row = s.get(QueueCounter, key, with_for_update=True)
        row.last += 1
        return f"{key}-{row.last:04d}"

    @staticmethod
    def _prefix(r: FlightRequest) -> str:
        """Số chính thức: HL-… bay hành lang, KV-… bay khu vực ngoài hành lang."""
        return "KV" if r.kind == "area" else "HL"

    # --- kiểm hồ sơ -------------------------------------------------------------------------------------------------
    def _check(self, r: FlightRequest, items: list[RequestItem], stage: str = "request"):
        start, end = min(i.starts_at for i in items), max(i.ends_at for i in items)
        elig = self.registry.eligibility(r.aircraft_id, r.pilot_id, start, end, r.bvlos, stage)
        if r.kind == "area" and self.area is not None:  # bay khu vực: vùng, trần, giờ phải khớp phạm vi giấy phép bay
            elig.missing += self.area.permit_missing(r, items)
        return elig

    def flight_dossier(self, flight_id: uuid.UUID):
        """Hồ sơ của chuyến đã xếp, kiểm như lần xác nhận cuối (kèm bảo hiểm). None khi chuyến không do xếp lịch tạo."""
        with self.sm() as s:
            i = s.scalar(select(RequestItem).where(RequestItem.flight_id == flight_id))
            if i is None:
                return None
            return self._check(s.get(FlightRequest, i.request_id), [i], stage="final")

    def flights_at_risk(self, now: dt.datetime | None = None, *, aircraft_id: uuid.UUID | None = None,
                        pilot_id: uuid.UUID | None = None, customer_id: uuid.UUID | None = None) -> list[tuple]:
        """Chuyến đã xếp, chưa bay, mà hồ sơ không còn đủ: [(yêu cầu, khung, thiếu)]. Bảo hiểm chỉ tính khi đã tới mốc T − 3."""
        now = now or _now()
        p = self.params()
        today = now.astimezone(TZ).date()
        q = select(RequestItem, FlightRequest).join(FlightRequest, RequestItem.request_id == FlightRequest.id).where(
            RequestItem.status == "scheduled", RequestItem.ends_at > now)
        for col, v in ((FlightRequest.aircraft_id, aircraft_id), (FlightRequest.pilot_id, pilot_id),
                       (FlightRequest.customer_id, customer_id)):
            if v is not None:
                q = q.where(col == v)
        out = []
        with self.sm() as s:
            rows = s.execute(q.order_by(RequestItem.starts_at)).all()
        for i, r in rows:
            f = self.ops.flight(i.flight_id) if i.flight_id else None
            if f is not None and f["state"] not in ("scheduled", "cleared", "suspended"):
                continue
            final = sub_workdays(i.day, p.final_confirmation_workdays, p) <= today
            elig = self._check(r, [i], stage="final" if final else "request")
            if not elig.eligible:
                out.append((r, i, elig.missing))
        return out

    def watch_dossiers(self, actor: Actor, now: dt.datetime | None = None, **who) -> int:
        """Kiểm lại hồ sơ của các chuyến đã xếp khi hồ sơ vừa đổi (giấy tờ bị từ chối, CT hỏng, khách bị tạm ngừng, đổi cấu hình)
        và sau mỗi kỳ xếp lịch. Không tự huỷ: ghi lý do, báo khách; Trưởng bộ phận thấy ở màn hình Hồ sơ; chuyến không được cho
        phép cất cánh khi hồ sơ còn thiếu. Mỗi yêu cầu một thông báo mỗi ngày cho cùng một bộ thiếu sót. Trả số chuyến có vấn đề."""
        now = now or _now()
        risky = self.flights_at_risk(now, **who)
        by_req: dict[uuid.UUID, list[tuple]] = defaultdict(list)
        for x in risky:
            by_req[x[0].id].append(x)
        for rows in by_req.values():
            r = rows[0][0]
            missing = list({(m.rule, m.detail): m for _, _, ms in rows for m in ms}.values())
            sig = hashlib.sha256(json.dumps(sorted([m.rule, m.detail] for m in missing) + sorted(str(i.id) for _, i, _ in rows),
                                            ensure_ascii=False).encode()).hexdigest()[:16]
            slots = ", ".join(f"{i.day:%d/%m/%Y} {item_label(i)}" for _, i, _ in rows)
            if self._tell(r, "dossier_at_risk", f"Chuyến đã xếp lịch không còn đủ hồ sơ ({r.queue_no})",
                          f"Khung {slots}. Thiếu: {self._missing_text(missing)}. Lịch vẫn giữ, nhưng chưa bổ sung đủ thì chuyến "
                          "không được cho phép cất cánh.", dedup=f"risk:{r.id}:{now.astimezone(TZ).date()}:{sig}"):
                with self.sm() as s:
                    for m in missing:
                        s.add(BlockReason(request_id=r.id, stage="watch", rule=m.rule, detail=m.detail[:300]))
                    s.commit()
                self.audit.record(actor, "scheduling.dossier_at_risk", target_type="flight_request", target_id=r.id,
                                  detail={"queue_no": r.queue_no, "items": [str(i.id) for _, i, _ in rows],
                                          "missing": [m.as_dict() for m in missing]})
        return len(risky)

    def _log_block(self, s: Session, actor: Actor, r: FlightRequest, stage: str, missing, item: RequestItem | None = None,
                   run_id: uuid.UUID | None = None) -> None:
        for m in missing:
            s.add(BlockReason(request_id=r.id, item_id=item and item.id, stage=stage, rule=m.rule, detail=m.detail[:300],
                              run_id=run_id))
        self.audit.record(actor, "scheduling.request.blocked", "rejected", target_type="flight_request", target_id=r.id,
                          detail={"queue_no": r.queue_no, "stage": stage, "item_id": item and str(item.id),
                                  "run_id": run_id and str(run_id), "missing": [m.as_dict() for m in missing]})
        titles = {"submit": "Hồ sơ chưa đủ, đã cấp số tạm", "recheck": "Hồ sơ vẫn chưa đủ", "run": "Chưa xếp lịch được do thiếu hồ sơ",
                  "final": "Khung bay bị huỷ ở lần xác nhận cuối"}
        self._tell(r, f"blocked_{stage}", f"{titles[stage]}: {r.queue_no}", self._missing_text(missing),
                   dedup=f"blocked:{stage}:{r.id}:{run_id or ''}:{item.id if item else ''}:{r.queue_no}")

    # --- nhận yêu cầu -----------------------------------------------------------------------------------------------
    def submit(self, actor: Actor, customer_id: uuid.UUID, *, aircraft_id: uuid.UUID, pilot_id: uuid.UUID, priority_group: int,
               bvlos: bool, block_ids: list[str], items: list[ItemIn], now: dt.datetime | None = None,
               kind: str = "corridor", extra_missing: list | None = None) -> tuple[FlightRequest, list]:
        """Nộp yêu cầu. `kind="area"` (bay khu vực, gọi từ b1.area sau khi đã kiểm vùng và giờ): mỗi khung là giờ tự khai
        (slot −1), khối là mã KV-… của vùng, không xét khung trong ngày và khối đang mở của hành lang."""
        now = now or _now()
        p = self.params()
        today = now.astimezone(TZ).date()
        problems = []
        days = sorted({i.day for i in items})
        if not items:
            problems.append("yêu cầu phải có ít nhất một khung bay")
        elif (days[-1] - days[0]).days >= p.max_request_days:
            problems.append(f"một yêu cầu tối đa {p.max_request_days} ngày liên tục")
        if any(i.day <= today or (i.day - today).days > p.booking_window_days for i in items):
            problems.append(f"khung bay phải từ ngày mai đến {p.booking_window_days} ngày tới")
        if kind == "area":
            if any(i.slot != -1 or i.starts_at is None or i.ends_at is None for i in items):
                problems.append("bay khu vực: mỗi khung là giờ tự khai")
            if len(block_ids) != 1 or not is_area_block(block_ids[0]):
                problems.append("bay khu vực: đúng một vùng bay")
        else:
            if any(not 0 <= i.slot < len(p.slot_starts) for i in items):
                problems.append(f"khung trong ngày từ 0 đến {len(p.slot_starts) - 1}")
            if len({(i.day, i.slot) for i in items}) != len(items):
                problems.append("khung bay bị lặp")
            if not block_ids or any(b not in p.open_blocks for b in block_ids):
                problems.append(f"khối đang mở: {', '.join(p.open_blocks)}")
        if not 1 <= priority_group <= 4:
            problems.append("nhóm ưu tiên từ 1 đến 4")
        with self.sm() as s:
            ac, cu = s.get(Aircraft, aircraft_id), s.get(Customer, customer_id)
            if ac is None or cu is None or ac.customer_id != cu.id:
                problems.append("phương tiện không thuộc khách hàng")
        if problems:
            self.audit.record(actor, "scheduling.request.submit", "rejected", target_type="customer", target_id=customer_id,
                              detail={"problems": problems})
            raise RequestError("; ".join(problems))

        with self.sm() as s:
            r = FlightRequest(queue_at=now, customer_id=cu.id, customer_tier=cu.tier, aircraft_id=ac.id, uas_id=ac.uas_id,
                              pilot_id=pilot_id, priority_group=priority_group, bvlos=bvlos, block_ids=sorted(block_ids),
                              created_by=actor.id, provisional=True, status="provisional", queue_no="", kind=kind)
            its = []
            for i in sorted(items, key=lambda x: (x.day, x.slot, x.starts_at or now)):
                st, en = (i.starts_at, i.ends_at) if kind == "area" else slot_window(i.day, i.slot, p)
                its.append(RequestItem(day=i.day, slot=i.slot, starts_at=st, ends_at=en))
            elig = self._check(r, its)
            elig.missing += extra_missing or []  # bay khu vực: thiếu phạm vi trên giấy phép bay (b1.area kiểm trước khi gọi)
            if elig.eligible:
                r.provisional, r.status, r.complete_at = False, "queued", now
                r.queue_no = self._next_no(s, self._prefix(r), now)
            else:
                r.hold_until = add_workdays(now, p.provisional_hold_workdays, p).astimezone(dt.timezone.utc)
                r.queue_no = self._next_no(s, "TAM", now)
            s.add(r)
            s.flush()
            for it in its:
                it.request_id = r.id
            s.add_all(its)
            if not elig.eligible:
                self._log_block(s, actor, r, "submit", elig.missing)
            s.commit()
            s.refresh(r)
        self.audit.record(actor, "scheduling.request.submit", target_type="flight_request", target_id=r.id,
                          after={"queue_no": r.queue_no, "status": r.status, "items": [[str(i.day), i.slot] for i in items]})
        if not r.provisional:
            self._tell(r, "queued", f"Đã nhận yêu cầu {r.queue_no}", "Hồ sơ đầy đủ. Yêu cầu sẽ được xét ở kỳ xếp lịch 16:00.",
                       dedup=f"queued:{r.id}")
        return r, elig.missing

    def recheck(self, actor: Actor, request_id: uuid.UUID, now: dt.datetime | None = None) -> tuple[FlightRequest, list]:
        """Khách bổ sung hồ sơ: trong thời hạn giữ chỗ thì nhận số chính thức, giữ nguyên thời điểm đến."""
        now = now or _now()
        with self.sm() as s:
            r = s.get(FlightRequest, request_id, with_for_update=True)
            if r.status != "provisional":
                return r, []
            if r.hold_until and r.hold_until < now:
                self._expire(s, actor, r)
                s.commit()
                return r, []
            its = list(s.scalars(select(RequestItem).where(RequestItem.request_id == r.id)).all())
            elig = self._check(r, its)
            if elig.eligible:
                before = {"queue_no": r.queue_no, "status": r.status}
                r.provisional, r.status, r.complete_at = False, "queued", now
                r.queue_no = self._next_no(s, self._prefix(r), r.queue_at)
                s.commit()
                self.audit.record(actor, "scheduling.request.complete", target_type="flight_request", target_id=r.id,
                                  before=before, after={"queue_no": r.queue_no, "status": r.status})
                self._tell(r, "queued", f"Hồ sơ đã đủ, số chính thức {r.queue_no}",
                           "Giữ nguyên thời điểm đến ban đầu. Yêu cầu sẽ được xét ở kỳ xếp lịch 16:00.", dedup=f"queued:{r.id}")
            else:
                self._log_block(s, actor, r, "recheck", elig.missing)
                s.commit()
            return r, elig.missing

    def amend_area(self, actor: Actor, request_id: uuid.UUID, items: list[ItemIn]) -> FlightRequest:
        """Bay khu vực: khách điều chỉnh giờ bay (vùng, trần do b1.area sửa) khi chưa có khung nào được xếp. Khung cũ huỷ với
        lý do AMENDED; giữ thời điểm đến và số thứ tự; yêu cầu quay lại chờ kỳ xếp lịch."""
        with self.sm() as s:
            r = s.get(FlightRequest, request_id, with_for_update=True)
            if r is None or r.kind != "area":
                raise RequestError("không có yêu cầu bay khu vực")
            old = list(s.scalars(select(RequestItem).where(RequestItem.request_id == r.id)).all())
            if r.status not in ("provisional", "queued", "not_scheduled") or any(i.status == "scheduled" for i in old):
                raise RequestError(f"chỉ điều chỉnh được khi chưa có khung nào được xếp (trạng thái {r.status}); "
                                   "đã xếp thì huỷ rồi nộp yêu cầu mới")
            before = {"status": r.status, "items": [[i.starts_at.isoformat(), i.ends_at.isoformat(), i.status] for i in old]}
            for i in old:
                if i.status in ("requested", "not_scheduled"):
                    i.status, i.last_reason = "cancelled", "AMENDED"
            for i in sorted(items, key=lambda x: x.starts_at):
                s.add(RequestItem(request_id=r.id, day=i.day, slot=-1, starts_at=i.starts_at, ends_at=i.ends_at))
            if r.status == "not_scheduled":
                r.status = "queued"
            s.commit()
            s.refresh(r)
        self.audit.record(actor, "scheduling.request.amend", target_type="flight_request", target_id=r.id, before=before,
                          after={"status": r.status, "items": [[i.starts_at.isoformat(), i.ends_at.isoformat()] for i in items]})
        self._tell(r, "amended", f"Đã nhận điều chỉnh {r.queue_no}", "Vùng, giờ hoặc độ cao bay đã cập nhật. Yêu cầu giữ nguyên "
                   "số thứ tự và được xét lại ở kỳ xếp lịch 16:00.", dedup=f"amend:{r.id}:{_now().isoformat()}")
        return r

    def _expire(self, s: Session, actor: Actor, r: FlightRequest) -> None:
        r.status = "expired"
        for it in s.scalars(select(RequestItem).where(RequestItem.request_id == r.id)).all():
            it.status, it.last_reason = "cancelled", "HOLD_EXPIRED"
        self.audit.record(actor, "scheduling.request.expire", target_type="flight_request", target_id=r.id,
                          detail={"queue_no": r.queue_no, "hold_until": r.hold_until})
        self._tell(r, "expired", f"Số tạm {r.queue_no} hết hạn giữ chỗ", "Hồ sơ không được bổ sung trong 3 ngày làm việc. "
                   "Vui lòng nộp yêu cầu mới.", dedup=f"expired:{r.id}")

    def cancel(self, actor: Actor, request_id: uuid.UUID) -> FlightRequest:
        with self.sm() as s:
            _lock_schedule(s)
            r = s.get(FlightRequest, request_id, with_for_update=True)
            before = r.status
            for it in s.scalars(select(RequestItem).where(RequestItem.request_id == r.id)).all():
                if it.status in ("requested", "scheduled"):
                    if it.flight_id:
                        self.ops.cancel_flight(it.flight_id)
                    it.status, it.last_reason = "cancelled", "CUSTOMER_CANCELLED"
            r.status = "cancelled"
            s.commit()
        self.audit.record(actor, "scheduling.request.cancel", target_type="flight_request", target_id=r.id,
                          before={"status": before}, after={"status": "cancelled"})
        return r

    def release_for_mission(self, actor: Actor, flight_ids: list[uuid.UUID], mission_ref: str, rebook_until: dt.datetime) -> list[str]:
        """F-08: khung đã xếp của các chuyến bị huỷ vì nhiệm vụ; yêu cầu được quyền đặt lại (xếp trước khi trùng khung)."""
        done = []
        with self.sm() as s:
            items = list(s.scalars(select(RequestItem).where(RequestItem.flight_id.in_(flight_ids)).with_for_update()))
            for i in items:
                r = s.get(FlightRequest, i.request_id, with_for_update=True)
                i.status, i.last_reason = "cancelled", "MISSION"
                if not r.rebook_right_until or r.rebook_right_until < rebook_until:
                    r.rebook_right_until = rebook_until
                done.append(r.queue_no)
                self._tell(r, "mission_cancelled", f"Lịch {i.day:%d/%m/%Y} {item_label(i)} ({r.queue_no}) bị huỷ vì nhiệm vụ",
                           f"Hành lang phục vụ nhiệm vụ an ninh – quốc phòng {mission_ref}. Yêu cầu của quý khách được quyền đặt lại "
                           f"(xếp trước khi trùng khung) đến {rebook_until.astimezone(TZ):%H:%M %d/%m/%Y}.", dedup=f"mission:{i.id}")
            s.commit()
        if items:
            self.audit.record(actor, "scheduling.release_for_mission", target_type="mission", target_id=mission_ref,
                              detail={"queue_nos": done, "rebook_until": rebook_until})
        return done

    # --- kỳ xếp lịch ------------------------------------------------------------------------------------------------
    def approve(self, actor: Actor, request_id: uuid.UUID, now: dt.datetime | None = None) -> SchedulingRun:
        """Trưởng bộ phận duyệt một yêu cầu đủ hồ sơ: xếp ngay các khung còn chờ, không đợi kỳ 16:00 (Vu chọn 20/12/2026).
        Cùng giới hạn như kỳ xếp lịch (khối đang mở, 1 chuyến mỗi khối, 2 chuyến toàn hành lang, vùng khu vực, nhiệm vụ, trạm);
        khung đã có người giữ thì không xếp được. Ai duyệt trước được khung trước; không đẩy lịch đã xếp."""
        now = now or _now()
        with self.sm() as s:
            r = s.get(FlightRequest, request_id)
            if r is None:
                raise RequestError("không có yêu cầu")
            if r.status not in ("provisional", "queued", "partial"):
                raise RequestError(f"yêu cầu đang ở trạng thái {r.status}, không duyệt được")
            its = list(s.scalars(select(RequestItem).where(RequestItem.request_id == r.id, RequestItem.status == "requested")).all())
            if not [i for i in its if i.starts_at > now]:
                raise RequestError("yêu cầu không còn khung nào chờ xếp")
            elig = self._check(r, its)
            if not elig.eligible:
                raise RequestError("hồ sơ chưa đủ: " + "; ".join(f"{m.rule} {m.detail}".strip() for m in elig.missing))
        run = self.run(actor, now, only=request_id)
        self.audit.record(actor, "scheduling.request.approve", target_type="flight_request", target_id=request_id,
                          detail={"run_id": str(run.id), "summary": run.summary})
        return run

    def reject(self, actor: Actor, request_id: uuid.UUID, note: str) -> FlightRequest:
        """Trưởng bộ phận từ chối yêu cầu, ghi lý do (khách đọc được). Khung chưa bay bị huỷ, chuyến đã xếp bị huỷ."""
        with self.sm() as s:
            _lock_schedule(s)
            r = s.get(FlightRequest, request_id, with_for_update=True)
            if r is None:
                raise RequestError("không có yêu cầu")
            if r.status in ("cancelled", "expired", "rejected"):
                raise RequestError(f"yêu cầu đang ở trạng thái {r.status}")
            before = r.status
            for it in s.scalars(select(RequestItem).where(RequestItem.request_id == r.id)).all():
                if it.status in ("requested", "scheduled"):
                    if it.flight_id:
                        self.ops.cancel_flight(it.flight_id)
                    it.status, it.last_reason = "cancelled", "REJECTED"
            r.status = "rejected"
            s.add(BlockReason(request_id=r.id, stage="review", rule="REJECTED", detail=note[:300]))
            self._tell(r, "rejected", f"Yêu cầu {r.queue_no} bị từ chối", f"Trưởng bộ phận quản lý hành lang từ chối: {note}",
                       dedup=f"rej:{r.id}")
            s.commit()
        self.audit.record(actor, "scheduling.request.reject", target_type="flight_request", target_id=request_id,
                          before={"status": before}, after={"status": "rejected"}, detail={"note": note})
        return r

    def run(self, actor: Actor, now: dt.datetime | None = None, only: uuid.UUID | None = None) -> SchedulingRun:
        """Kỳ xếp lịch. `only`: duyệt một yêu cầu (approve): chỉ xét yêu cầu đó, xếp được cả khung từ hôm nay (còn chưa tới giờ)."""
        now = now or _now()
        p = self.params()
        today = now.astimezone(TZ).date()
        tomorrow = today + dt.timedelta(days=1)
        run_id = uuid.uuid4()
        decisions: list[dict] = []
        with self.sm() as s:
            _lock_schedule(s)
            # 1. Số tạm: quá hạn giữ chỗ thì hết hiệu lực; còn hạn thì kiểm lại, đủ thì lên số chính thức, thiếu thì ghi chặn.
            q1 = select(FlightRequest).where(FlightRequest.status == "provisional")
            if only:
                q1 = q1.where(FlightRequest.id == only)
            for r in s.scalars(q1.with_for_update()).all():
                if r.hold_until and r.hold_until < now:
                    self._expire(s, actor, r)
                    decisions.append({"queue_no": r.queue_no, "decision": "expired", "reason": "HOLD_EXPIRED"})
                    continue
                its = list(s.scalars(select(RequestItem).where(RequestItem.request_id == r.id)).all())
                elig = self._check(r, its)
                if elig.eligible:
                    r.provisional, r.status, r.complete_at = False, "queued", now
                    r.queue_no = self._next_no(s, self._prefix(r), r.queue_at)
                else:
                    self._log_block(s, actor, r, "run", elig.missing, run_id=run_id)
                    decisions.append({"queue_no": r.queue_no, "decision": "blocked", "reason": [m.rule for m in elig.missing]})
            s.flush()

            # 2. Ứng viên: khung còn chờ của yêu cầu đã có số chính thức, trong cửa sổ đặt chỗ.
            q2 = select(FlightRequest).where(FlightRequest.status.in_(("queued", "partial", "scheduled")))
            if only:
                q2 = q2.where(FlightRequest.id == only)
            reqs = {r.id: r for r in s.scalars(q2).all()}
            open_items = s.scalars(select(RequestItem).where(
                RequestItem.status == "requested", RequestItem.request_id.in_(reqs.keys())).with_for_update()).all()
            future = (lambda i: i.starts_at > now) if only else (lambda i: i.day >= tomorrow)
            pending = [i for i in open_items if future(i) and (i.day - today).days <= p.booking_window_days]
            stale = [i for i in open_items if not future(i)]
            for i in stale:
                i.status, i.last_reason, i.decided_in_run = "not_scheduled", "SLOT_PASSED", run_id

            # 3. Kiểm lại hồ sơ từng yêu cầu; thiếu thì chặn, ghi lý do, không xếp.
            by_req: dict[uuid.UUID, list[RequestItem]] = defaultdict(list)
            for i in pending:
                by_req[i.request_id].append(i)
            eligible_items: list[RequestItem] = []
            for rid, its in by_req.items():
                r = reqs[rid]
                elig = self._check(r, its)
                if elig.eligible:
                    eligible_items += its
                    continue
                self._log_block(s, actor, r, "run", elig.missing, run_id=run_id)
                for i in its:
                    i.last_reason = "INELIGIBLE"
                    if i.day <= tomorrow:  # không còn kỳ xếp lịch nào trước khung này
                        i.status, i.decided_in_run = "not_scheduled", run_id
                    decisions.append({"queue_no": r.queue_no, "item_id": str(i.id), "day": str(i.day), "slot": i.slot,
                                      "decision": "blocked", "reason": [m.rule for m in elig.missing]})

            # 4. Chiếm chỗ hiện có, rồi xếp theo thứ tự ưu tiên.
            #    Hành lang: theo khung và khối (1 chuyến mỗi khối, 2 chuyến toàn hành lang). Bay khu vực: theo giờ tự khai, tách
            #    biệt 4 chiều với mọi chuyến đã xếp (b1.area). Chuyến hành lang cũng không được trùng giờ với vùng khu vực chạm khối.
            occupied: dict[tuple[dt.date, int], list[set]] = defaultdict(list)
            placed: list[dict] = []  # mọi khung đã xếp: {queue_no, kind, block_ids, starts_at, ends_at}
            for i in s.scalars(select(RequestItem).where(RequestItem.status == "scheduled",
                                                         RequestItem.day >= (today if only else tomorrow))).all():
                rr = reqs.get(i.request_id) or s.get(FlightRequest, i.request_id)
                if i.slot >= 0:
                    occupied[(i.day, i.slot)].append(set(rr.block_ids))
                placed.append({"queue_no": rr.queue_no, "kind": rr.kind, "block_ids": rr.block_ids, "starts_at": i.starts_at,
                               "ends_at": i.ends_at, "aircraft_id": rr.aircraft_id, "pilot_id": rr.pilot_id})
            eligible_items.sort(key=lambda i: (order_key(reqs[i.request_id], now), i.day, i.slot, i.starts_at))
            inputs = [[reqs[i.request_id].queue_no, str(i.day), i.slot] for i in eligible_items]
            for i in eligible_items:
                r = reqs[i.request_id]
                blocks = set(r.block_ids)
                here = occupied[(i.day, i.slot)]
                lock = conflict = None
                # Một phương tiện, một người điều khiển chỉ ở một nơi mỗi lúc, dù chuyến kia ở khối khác hay bay khu vực.
                overlap = [x for x in placed if x["starts_at"] < i.ends_at and x["ends_at"] > i.starts_at]
                if busy := next((x for x in overlap if x["aircraft_id"] == r.aircraft_id), None):
                    reason, conflict = "AIRCRAFT_BUSY", busy["queue_no"]
                elif busy := next((x for x in overlap if x["pilot_id"] == r.pilot_id), None):
                    reason, conflict = "PILOT_BUSY", busy["queue_no"]
                elif r.kind == "area":
                    touched = self.area.corridor_blocks_touching(r.block_ids, p) if self.area else []
                    mission = self.mission_conflict(touched, i.starts_at, i.ends_at) if self.mission_conflict and touched else None
                    same_time = [x for x in placed if x["kind"] == "area" and x["starts_at"] < i.ends_at and x["ends_at"] > i.starts_at]
                    conflict = self.area.conflict(r.block_ids, i.starts_at, i.ends_at, placed, p) if self.area else None
                    if self.area is None:
                        reason = "AREA_DISABLED"
                    elif mission:
                        reason = "MISSION_MODE"
                    elif len(same_time) >= p.area_max_concurrent:
                        reason = "AREA_FULL"
                    elif conflict:
                        reason = "AIRSPACE_TAKEN"
                    else:
                        reason = None
                else:
                    mission = self.mission_conflict(r.block_ids, i.starts_at, i.ends_at) if self.mission_conflict else None
                    lock = self.segment_lock(r.block_ids, i.starts_at, i.ends_at) if self.segment_lock else None
                    if mission:
                        reason = "MISSION_MODE"
                    elif lock:
                        reason = "STATION_DOWN"
                    elif not blocks <= set(p.open_blocks):
                        reason = "BLOCK_CLOSED"
                    elif len(here) >= p.max_concurrent_corridor:
                        reason = "CORRIDOR_FULL"
                    elif any(sum(b in o for o in here) >= p.max_flights_per_block for b in blocks):
                        reason = "BLOCK_TAKEN"
                    elif self.area and (conflict := self.area.conflict(
                            r.block_ids, i.starts_at, i.ends_at, [x for x in placed if x["kind"] == "area"], p)):
                        reason = "AREA_TAKEN"
                    else:
                        reason = None
                if reason == "STATION_DOWN" and i.day > tomorrow:  # còn kỳ xếp lịch sau: giữ chờ, trạm có thể hoạt động lại
                    i.last_reason = reason
                    decisions.append({"queue_no": r.queue_no, "item_id": str(i.id), "day": str(i.day), "slot": i.slot,
                                      "decision": "held", "reason": reason, "detail": lock})
                    continue
                if reason:
                    i.status, i.last_reason, i.decided_in_run = "not_scheduled", reason, run_id
                    self._tell(r, "not_scheduled", f"Không xếp được {i.day} {item_label(i)} ({r.queue_no})",
                               {"MISSION_MODE": "Hành lang đang phục vụ nhiệm vụ an ninh – quốc phòng trong vùng và khung giờ này.",
                                "BLOCK_CLOSED": "Khối chưa mở.", "CORRIDOR_FULL": "Hành lang đã đủ 2 chuyến trong khung này.",
                                "BLOCK_TAKEN": "Khối đã được xếp cho yêu cầu ưu tiên hơn.",
                                "STATION_DOWN": f"{lock}. Không còn kỳ xếp lịch nào trước khung này.",
                                "AREA_TAKEN": f"Khối trùng giờ với vùng bay khu vực đã xếp cho yêu cầu ưu tiên hơn ({conflict}).",
                                "AREA_FULL": f"Đã đủ {p.area_max_concurrent} chuyến bay khu vực đồng thời trong khung giờ này.",
                                "AIRSPACE_TAKEN": f"Vùng bay không tách biệt với chuyến đã xếp cho yêu cầu ưu tiên hơn ({conflict}): "
                                                  f"cần cách ngang ít nhất {p.area_separation_m:g} m hoặc cách tầng "
                                                  f"{p.area_vertical_sep_m:g} m. Có thể chọn vùng hoặc giờ khác.",
                                "AIRCRAFT_BUSY": f"Phương tiện {r.uas_id} đã có chuyến khác trong khung giờ này ({conflict}).",
                                "PILOT_BUSY": f"Người điều khiển đã có chuyến khác trong khung giờ này ({conflict}).",
                                "AREA_DISABLED": "Bay khu vực chưa được bật trên hệ thống."}[reason],
                               dedup=f"ns:{i.id}")
                    d = {"queue_no": r.queue_no, "item_id": str(i.id), "day": str(i.day), "slot": i.slot,
                         "decision": "not_scheduled", "reason": reason}
                    if conflict:
                        d["conflict_with"] = conflict
                    decisions.append(d)
                    continue
                if r.kind == "area":
                    self.area.materialize(actor, r.block_ids[0], i.starts_at, i.ends_at)
                i.flight_id = self.ops.create_flight(request_ref=r.queue_no, uas_id=r.uas_id, customer_id=r.customer_id,
                                                     starts_at=i.starts_at, ends_at=i.ends_at, block_ids=r.block_ids, bvlos=r.bvlos)
                i.status, i.last_reason, i.decided_in_run = "scheduled", None, run_id
                if i.slot >= 0:
                    here.append(blocks)
                placed.append({"queue_no": r.queue_no, "kind": r.kind, "block_ids": r.block_ids, "starts_at": i.starts_at,
                               "ends_at": i.ends_at, "aircraft_id": r.aircraft_id, "pilot_id": r.pilot_id})
                where = (f"vùng bay {r.block_ids[0]}" if r.kind == "area" else ", ".join(b.replace("block-", "Khối ") for b in r.block_ids))
                self._tell(r, "scheduled", f"Đã xếp lịch {i.day} {item_label(i)} ({r.queue_no})",
                           f"Từ {i.starts_at.astimezone(TZ):%H:%M} đến {i.ends_at.astimezone(TZ):%H:%M} ngày {i.day:%d/%m/%Y}, "
                           f"{where}. Đây là lịch bay nội bộ của hành lang, không phải phép bay.", dedup=f"sch:{i.id}")
                d = {"queue_no": r.queue_no, "item_id": str(i.id), "day": str(i.day), "slot": i.slot,
                     "decision": "scheduled", "flight_id": str(i.flight_id)}
                warn = self._weather_warning(r, i)
                if warn:
                    d["weather"] = warn
                decisions.append(d)
            s.flush()

            # 5. Xác nhận lần cuối T − 3 ngày làm việc (kể cả khung vừa xếp sát ngày).
            for i in s.scalars(select(RequestItem).where(RequestItem.status == "scheduled", RequestItem.final_checked_at.is_(None),
                                                         RequestItem.day >= tomorrow, RequestItem.request_id.in_(reqs.keys())
                                                         if only else true())).all():
                if sub_workdays(i.day, p.final_confirmation_workdays, p) > today:
                    continue
                r = reqs.get(i.request_id) or s.get(FlightRequest, i.request_id)
                elig = self._check(r, [i], stage="final")
                i.final_checked_at = now
                if elig.eligible:
                    continue
                self.ops.cancel_flight(i.flight_id)
                i.status, i.last_reason = "cancelled", "FINAL_CHECK_FAILED"
                self._log_block(s, actor, r, "final", elig.missing, item=i, run_id=run_id)
                decisions.append({"queue_no": r.queue_no, "item_id": str(i.id), "day": str(i.day), "slot": i.slot,
                                  "decision": "cancelled", "reason": [m.rule for m in elig.missing]})

            # 6. Nhắc việc T − 7, T − 3, T − 1 (ngày lịch) cho khung đã xếp.
            for i in s.scalars(select(RequestItem).where(RequestItem.status == "scheduled", RequestItem.day >= tomorrow,
                                                         RequestItem.request_id.in_(reqs.keys()) if only else true())).all():
                r = reqs.get(i.request_id) or s.get(FlightRequest, i.request_id)
                for k in (1, 3, 7):  # mốc gần nhất đã tới
                    if (i.day - today).days <= k:
                        self._tell(r, f"reminder_t{k}", f"Nhắc lịch bay T − {k}: {i.day:%d/%m/%Y} {item_label(i)} ({r.queue_no})",
                                   "Kiểm tra lại hồ sơ, bảo hiểm và phương tiện." + (" Hồ sơ được xác nhận lần cuối ở mốc T − 3 ngày làm việc."
                                                                                    if k == 7 else ""), dedup=f"rem{k}:{i.id}")
                        break  # mỗi kỳ chỉ nhắc mốc gần nhất

            # 7. Trạng thái yêu cầu và mốc 3 ngày làm việc.
            overdue = []
            for r in reqs.values():
                its = s.scalars(select(RequestItem).where(RequestItem.request_id == r.id)).all()
                st = {i.status for i in its}
                if "requested" not in st and r.status != "cancelled":
                    r.status = "scheduled" if st == {"scheduled"} else "partial" if "scheduled" in st else "not_scheduled"
                elif "scheduled" in st:
                    r.status = "partial"
                if "requested" in st and r.complete_at and add_workdays(r.complete_at, p.scheduling_deadline_workdays, p) < now:
                    overdue.append(r.queue_no)

            counts = defaultdict(int)
            for d in decisions:
                counts[d["decision"]] += 1
            run = SchedulingRun(id=run_id, run_at=now, kind="approval" if only else "daily", triggered_by=actor.label,
                                inputs_hash=hashlib.sha256(json.dumps({"inputs": inputs, "params": p.__dict__},
                                                                      sort_keys=True, default=str).encode()).hexdigest(),
                                decisions=decisions, summary={**counts, "overdue_requests": overdue})
            s.add(run)
            s.commit()
        self.audit.record(actor, "scheduling.run.approval" if only else "scheduling.run", target_type="scheduling_run", target_id=run_id,
                          detail={"run_at": now, "summary": run.summary, "inputs_hash": run.inputs_hash})
        if not only:  # sau xác nhận cuối T − 3 vẫn kiểm lại hồ sơ mỗi kỳ đến ngày bay
            self.watch_dossiers(actor, now)
        return run

    # --- tra cứu ----------------------------------------------------------------------------------------------------

    def request(self, request_id: uuid.UUID) -> FlightRequest | None:
        with self.sm() as s:
            return s.get(FlightRequest, request_id)

    def queue_position(self, r: FlightRequest) -> int | None:
        """Vị trí trong hàng chờ (công khai): số yêu cầu chính thức còn chờ đứng trước, theo thứ tự xét, cộng 1."""
        if r.status not in ("queued", "partial"):
            return None
        now = _now()
        with self.sm() as s:
            waiting = s.scalars(select(FlightRequest).where(FlightRequest.status.in_(("queued", "partial")))).all()
        return 1 + sum(order_key(w, now) < order_key(r, now) for w in waiting)

    def availability(self, start: dt.date, end: dt.date) -> list[dict]:
        p = self.params()
        with self.sm() as s:
            rows = s.execute(select(RequestItem, FlightRequest).join(FlightRequest, RequestItem.request_id == FlightRequest.id)
                             .where(RequestItem.day >= start, RequestItem.day <= end,
                                    RequestItem.status.in_(("scheduled", "requested")))).all()
        used: dict[tuple, dict] = defaultdict(lambda: {"scheduled_blocks": [], "waiting": 0})
        for it, r in rows:
            k = (it.day, it.slot)
            if it.status == "scheduled":
                used[k]["scheduled_blocks"] += r.block_ids
            else:
                used[k]["waiting"] += 1
        out = []
        d = start
        while d <= end:
            for slot in range(len(p.slot_starts)):
                u = used[(d, slot)]
                st, en = slot_window(d, slot, p)
                out.append({"day": str(d), "slot": slot, "starts_at": st, "ends_at": en,
                            "free_blocks": [b for b in p.open_blocks if u["scheduled_blocks"].count(b) < p.max_flights_per_block],
                            "scheduled_blocks": sorted(u["scheduled_blocks"]), "waiting_items": u["waiting"]})
            d += dt.timedelta(days=1)
        return out

    # ---------- số liệu theo kỳ (F-09) ----------

    def period_stats(self, since: dt.datetime, until: dt.datetime) -> dict:
        """Yêu cầu bay nhận trong kỳ theo trạng thái hiện tại; lần chặn trong kỳ theo quy tắc (AT-01)."""
        from b1.periodstats import count_by, in_period
        with self.sm() as s:
            by_status = count_by(s, FlightRequest.status, in_period(FlightRequest.created_at, since, until))
            blocks = count_by(s, BlockReason.rule, in_period(BlockReason.at, since, until))
        return {"requests_received": sum(by_status.values()), "requests_by_status": by_status,
                "blocks": sum(blocks.values()), "blocks_by_rule": blocks}
