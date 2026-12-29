"""Xếp lịch bay (F-02; Đặc tả B1 v0.1, Mục 4.3).

- Nhận yêu cầu: hồ sơ đầy đủ thì cấp số HL-YYYYMMDD-NNNN kèm thời điểm đến từng giây; chưa đủ thì cấp số tạm, giữ chỗ
  3 ngày làm việc. Mọi lần chặn ghi lý do (bảng block_reason) và nhật ký truy vết (AT-01).
- Kỳ xếp lịch 16:00: kiểm lại hồ sơ, xếp theo thứ tự nhóm ưu tiên → quyền đặt lại → hạng khách hàng → số thứ tự,
  trong giới hạn khối đang mở, 1 chuyến mỗi khối mỗi khung, 2 chuyến đồng thời toàn hành lang.
- Xác nhận lần cuối T − 3 ngày làm việc: kiểm lại hồ sơ kèm bảo hiểm; thiếu thì huỷ khung và ghi lý do.

- Hạn mức: mỗi khách tối đa `max_slots_per_customer_week` khung mỗi tuần trên một khối, không ai giữ được cả tuần.

Chưa làm trong bản này (ghi trong docs/scheduling.md): hạn mức khung hạng C, trần giữ chỗ định kỳ nhóm 2, ngưỡng vắng
mặt và huỷ muộn, nhắc việc T − 7/T − 3/T − 1.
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
from b1.registry.models import Aircraft, Customer, Pilot
from b1.registry.service import CUSTOMER_SUSPENDED, Eligibility, Missing, RegistryService, norm_id
from b1.scheduling.calendar import (TZ, Params, add_workdays, last_run_before, param_problem, slot_window, sub_workdays,
                                    week_of)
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


STATUS_VI = {"provisional": "số tạm", "queued": "đang chờ xếp lịch", "partial": "xếp được một phần", "scheduled": "đã xếp lịch",
             "not_scheduled": "không xếp được", "expired": "hết hạn bổ sung hồ sơ", "cancelled": "đã huỷ", "rejected": "bị từ chối"}


def settled_status(r: FlightRequest, items: list[RequestItem]) -> str:
    """Trạng thái yêu cầu theo các khung còn tính: bỏ khung cũ đã thay khi điều chỉnh và khung khách đã bỏ."""
    st = {i.status for i in items if i.last_reason not in ("AMENDED", "CUSTOMER_CANCELLED")}
    if not st:
        return "cancelled"
    if "requested" in st:
        return "partial" if "scheduled" in st else r.status
    return "scheduled" if st == {"scheduled"} else "partial" if "scheduled" in st else "not_scheduled"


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
        self._tell(r, "weather_warning", f"Cảnh báo thời tiết {i.day:%d/%m/%Y} {item_label(i)} ({r.queue_no})",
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
        if problem := param_problem(key, value, self.params()):
            raise RequestError(problem)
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
    def _check(self, r: FlightRequest, items: list[RequestItem], stage: str = "request", now: dt.datetime | None = None):
        """Kiểm từng khung (giấy cũ và giấy mới nối tiếp nhau vẫn đủ), gộp thiếu sót. Khung đã tới mốc T − 3 thì kiểm cả bảo hiểm
        ngay, để không xếp rồi huỷ liền ở lần xác nhận cuối."""
        p, today = self.params(), (now or _now()).astimezone(TZ).date()
        found: dict[tuple[str, str], list[dt.date]] = {}
        for i in items:
            st = "final" if stage == "final" or sub_workdays(i.day, p.final_confirmation_workdays, p) <= today else stage
            for m in self.registry.eligibility(r.aircraft_id, r.pilot_id, i.starts_at, i.ends_at, r.bvlos, st).missing:
                found.setdefault((m.rule, m.detail), []).append(i.day)
        all_days = {i.day for i in items}
        elig = Eligibility([Missing(rule, detail if set(days) == all_days else
                                    f"{detail}: ngày {', '.join(f'{d:%d/%m/%Y}' for d in sorted(set(days)))}")
                            for (rule, detail), days in found.items()])
        if r.kind == "area" and self.area is not None:  # bay khu vực: vùng, trần, giờ phải khớp phạm vi giấy phép bay
            elig.missing += self.area.permit_missing(r, items)
        return elig

    def insurance_due(self, r: FlightRequest, items: list[RequestItem], now: dt.datetime | None = None) -> dt.date | None:
        """Hồ sơ còn thiếu bảo hiểm nhưng chưa tới mốc T − 3: hạn phải có bảo hiểm (để nhắc sớm). None khi không thiếu."""
        if not items:
            return None
        p = self.params()
        for i in sorted(items, key=lambda x: x.starts_at):
            e = self.registry.eligibility(r.aircraft_id, r.pilot_id, i.starts_at, i.ends_at, r.bvlos, "final")
            if any(m.rule == "INSURANCE" for m in e.missing):
                return sub_workdays(i.day, p.final_confirmation_workdays, p)
        return None

    # --- hạn mức, chỗ đã chiếm ------------------------------------------------------------------------------------------
    @staticmethod
    def _used(kind: str, block_ids: list[str], item: RequestItem, p: Params) -> set[tuple]:
        """Khung một khung bay chiếm, tính vào hạn mức tuần: {(thứ Hai của tuần, khối, khoá)}. Bay khu vực (`block_ids` là các khối
        hành lang vùng đó chạm) chiếm mọi khung hành lang trùng giờ; hai giờ bay trong cùng một khung chỉ tính một."""
        wk = week_of(item.day)
        if kind == "corridor":
            return {(wk, b, item.id or id(item)) for b in block_ids}
        out = set()
        for n in range(len(p.slot_starts)):
            st, en = slot_window(item.day, n, p)
            if st < item.ends_at and en > item.starts_at:
                out |= {(wk, b, (item.day, n)) for b in block_ids}
        return out

    def _counted_blocks(self, r: FlightRequest, p: Params) -> list[str]:
        """Khối hành lang mà yêu cầu chiếm chỗ: khối đã chọn, hoặc khối mà vùng bay khu vực chạm."""
        if r.kind == "corridor":
            return r.block_ids
        return self.area.corridor_blocks_touching(r.block_ids, p) if self.area else []

    def _held(self, s: Session, customer_id: uuid.UUID, days: list[dt.date], statuses: tuple[str, ...], p: Params,
              skip: uuid.UUID | None = None) -> set[tuple]:
        """Khung khách đang giữ ở các trạng thái `statuses` trong các tuần của `days` (xem `_used`)."""
        if not days:
            return set()
        q = select(RequestItem, FlightRequest).join(FlightRequest, RequestItem.request_id == FlightRequest.id).where(
            FlightRequest.customer_id == customer_id, RequestItem.status.in_(statuses),
            RequestItem.day >= week_of(min(days)), RequestItem.day < week_of(max(days)) + dt.timedelta(days=7))
        if skip:
            q = q.where(FlightRequest.id != skip)
        out, blocks = set(), {}
        for i, r in s.execute(q):
            if r.id not in blocks:
                blocks[r.id] = self._counted_blocks(r, p)
            out |= self._used(r.kind, blocks[r.id], i, p)
        return out

    def quota_problems(self, s: Session, customer_id: uuid.UUID, kind: str, block_ids: list[str], its: list[RequestItem], p: Params,
                       skip: uuid.UUID | None = None) -> list[str]:
        """Tuần và khối mà khách sẽ vượt hạn mức nếu nhận thêm các khung này, tính cả yêu cầu đang chờ."""
        if not block_ids:
            return []
        have = self._held(s, customer_id, [i.day for i in its], ("requested", "scheduled"), p, skip)
        want = set().union(*(self._used(kind, block_ids, i, p) for i in its)) - have
        out = []
        for wk, b in sorted({k[:2] for k in want}):
            h, w = (sum(k[:2] == (wk, b) for k in x) for x in (have, want))
            if h + w > p.max_slots_per_customer_week:
                out.append(f"tuần {wk:%d/%m/%Y}, {b.replace('block-', 'Khối ')}: mỗi khách tối đa {p.max_slots_per_customer_week} khung, "
                           f"đang giữ {h}, xin thêm {w}" + (" (vùng bay chiếm khung của khối này)" if kind == "area" else ""))
        return out

    def _taken_slots(self, items: list[RequestItem], block_ids: list[str]) -> list[RequestItem]:
        """Khung hành lang đã kín với các khối này: đã có chuyến, đủ số chuyến toàn hành lang, hoặc vùng khu vực đã chiếm."""
        free = {(x["day"], x["slot"]): set(x["free_blocks"]) for x in self.availability(min(i.day for i in items), max(i.day for i in items))}
        return [i for i in items if not set(block_ids) <= free[(str(i.day), i.slot)]]

    def submit_warnings(self, r: FlightRequest, now: dt.datetime | None = None) -> list[dict]:
        """Điều khách nên biết ngay khi nộp: cùng phương tiện đã có yêu cầu khác trùng giờ, còn thiếu bảo hiểm."""
        with self.sm() as s:
            its = list(s.scalars(select(RequestItem).where(RequestItem.request_id == r.id)).all())
        return self._draft_warnings(r, its, now)

    def check_draft(self, customer_id: uuid.UUID, *, aircraft_id: uuid.UUID, pilot_id: uuid.UUID, bvlos: bool, items: list[ItemIn],
                    now: dt.datetime | None = None) -> tuple[list, list[dict]]:
        """Kiểm hồ sơ cho các khung hành lang khách đang chọn, đúng cách kiểm khi nộp, không lưu gì. Trả (thiếu, cảnh báo)."""
        r, its = self._draft(customer_id, aircraft_id, pilot_id, bvlos, items)
        return self._check(r, its, now=now).missing, self._draft_warnings(r, its, now)

    def _draft(self, customer_id: uuid.UUID, aircraft_id: uuid.UUID, pilot_id: uuid.UUID, bvlos: bool,
               items: list[ItemIn]) -> tuple[FlightRequest, list[RequestItem]]:
        p, its = self.params(), []
        for i in items:
            if not 0 <= i.slot < len(p.slot_starts):
                raise RequestError(f"không có khung {i.slot + 1}")
            st, en = slot_window(i.day, i.slot, p)
            its.append(RequestItem(day=i.day, slot=i.slot, starts_at=st, ends_at=en))
        return FlightRequest(id=uuid.uuid4(), customer_id=customer_id, aircraft_id=aircraft_id, pilot_id=pilot_id, bvlos=bvlos,
                             kind="corridor", block_ids=[]), its

    def ready_aircraft(self, customer_id: uuid.UUID, pilot_id: uuid.UUID, bvlos: bool, item: ItemIn) -> dict[uuid.UUID, bool]:
        """Mỗi phương tiện đang dùng của khách có đủ hồ sơ cho khung này không (kiểm như khi nộp)."""
        with self.sm() as s:
            ids = list(s.scalars(select(Aircraft.id).where(Aircraft.customer_id == customer_id, Aircraft.retired.is_(False))))
        return {a: self._check(*self._draft(customer_id, a, pilot_id, bvlos, [item])).eligible for a in ids}

    def _draft_warnings(self, r: FlightRequest, its: list[RequestItem], now: dt.datetime | None) -> list[dict]:
        out = []
        with self.sm() as s:
            others = s.execute(select(RequestItem, FlightRequest).join(FlightRequest, RequestItem.request_id == FlightRequest.id).where(
                FlightRequest.id != r.id, RequestItem.status.in_(("requested", "scheduled")),
                (FlightRequest.aircraft_id == r.aircraft_id) | (FlightRequest.pilot_id == r.pilot_id),
                RequestItem.starts_at < max(i.ends_at for i in its), RequestItem.ends_at > min(i.starts_at for i in its))).all()
        dup = sorted({o.queue_no for x, o in others if any(x.starts_at < i.ends_at and x.ends_at > i.starts_at for i in its)})
        if dup:
            out.append({"code": "OVERLAP", "message": f"Phương tiện hoặc người điều khiển này đã có yêu cầu khác trùng giờ ({', '.join(dup)}). "
                                                      "Chỉ một chuyến trong cùng giờ được xếp; huỷ yêu cầu không dùng nữa."})
        due = self.insurance_due(r, its, now)
        if due and not any(m.rule == "INSURANCE" for m in self._check(r, its, now=now).missing):
            out.append({"code": "INSURANCE_DUE", "due": str(due), "message": f"Chưa có bảo hiểm đã xác nhận. Phải có trước {due:%d/%m/%Y} (3 ngày làm việc "
                                                      "trước ngày bay), nếu không khung bay sẽ bị huỷ."})
        return out

    def set_priority(self, actor: Actor, request_id: uuid.UUID, group: int) -> FlightRequest:
        """Trưởng bộ phận đổi nhóm ưu tiên khi căn cứ khách nêu không đúng với nhóm đã khai."""
        with self.sm() as s:
            r = s.get(FlightRequest, request_id, with_for_update=True)
            if r is None:
                raise RequestError("không có yêu cầu")
            if r.status not in ("provisional", "queued", "partial"):
                raise RequestError(f"yêu cầu đang ở trạng thái: {STATUS_VI.get(r.status, r.status)}, không đổi nhóm ưu tiên được")
            before = {"priority_group": r.priority_group, "confirmed": r.priority_confirmed}
            r.priority_group, r.priority_confirmed = group, True
            s.commit()
        self.audit.record(actor, "scheduling.request.priority", target_type="flight_request", target_id=request_id, before=before,
                          after={"priority_group": group, "confirmed": True})
        if group != before["priority_group"]:
            self._tell(r, "priority", f"Nhóm ưu tiên của {r.queue_no} là nhóm {group}",
                       f"Trưởng bộ phận đổi từ nhóm {before['priority_group']} sang nhóm {group}.", dedup=f"prio:{r.id}:{group}:{_now().isoformat()}")
        return r

    def open_requests_of(self, aircraft_id: uuid.UUID) -> list[str]:
        """Số thứ tự các yêu cầu còn khung chờ hoặc đã xếp chưa bay của phương tiện."""
        with self.sm() as s:
            return sorted(set(s.scalars(select(FlightRequest.queue_no).join(RequestItem, RequestItem.request_id == FlightRequest.id).where(
                FlightRequest.aircraft_id == aircraft_id, RequestItem.status.in_(("requested", "scheduled")), RequestItem.ends_at > _now()))))

    def set_tier(self, customer_id: uuid.UUID, tier: str) -> None:
        """Đổi hạng khách hàng: áp cho cả yêu cầu đang chờ, để yêu cầu gửi trước không đứng sau yêu cầu gửi sau của cùng khách."""
        with self.sm() as s:
            for r in s.scalars(select(FlightRequest).where(FlightRequest.customer_id == customer_id, FlightRequest.status.in_(
                    ("provisional", "queued", "partial"))).with_for_update()):
                r.customer_tier = tier
            s.commit()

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
        if who:
            self._watch_waiting(actor, now, **who)
        risky = self.flights_at_risk(now, **who)
        by_req: dict[uuid.UUID, list[tuple]] = defaultdict(list)
        for x in risky:
            by_req[x[0].id].append(x)
        restored = self._restored_counts([rows[0][0] for rows in by_req.values()])
        for rows in by_req.values():
            r = rows[0][0]
            missing = list({(m.rule, m.detail): m for _, _, ms in rows for m in ms}.values())
            if self._only_suspended(missing):
                continue  # đã có một thông báo tạm ngừng kèm lý do; báo thêm từng yêu cầu chỉ che mất lý do đó
            sig = hashlib.sha256(json.dumps(sorted([m.rule, m.detail] for m in missing) + sorted(str(i.id) for _, i, _ in rows),
                                            ensure_ascii=False).encode()).hexdigest()[:16]
            slots = ", ".join(f"{i.day:%d/%m/%Y} {item_label(i)}" for _, i, _ in rows)
            if self._tell(r, "dossier_at_risk", f"Chuyến đã xếp lịch không còn đủ hồ sơ ({r.queue_no})",
                          f"Khung {slots}. Thiếu: {self._missing_text(missing)}. Lịch vẫn giữ, nhưng chưa bổ sung đủ thì chuyến "
                          "không được cho phép cất cánh.", dedup=f"risk:{r.id}:{now.astimezone(TZ).date()}:{sig}:{restored.get(r.id, 0)}"):
                with self.sm() as s:
                    for m in missing:
                        s.add(BlockReason(request_id=r.id, stage="watch", rule=m.rule, detail=m.detail[:300]))
                    s.commit()
                self.audit.record(actor, "scheduling.dossier_at_risk", target_type="flight_request", target_id=r.id,
                                  detail={"queue_no": r.queue_no, "items": [str(i.id) for _, i, _ in rows],
                                          "missing": [m.as_dict() for m in missing]})
        self._tell_restored(now, set(by_req), **who)
        return len(risky)

    _DOSSIER_KINDS = ("dossier_at_risk", "dossier_incomplete", "dossier_restored")

    def _dossier_history(self, reqs: list[FlightRequest], kinds: tuple[str, ...]) -> dict[str, list[tuple[uuid.UUID, str]]]:
        return self.notify.history({r.customer_id for r in reqs}, [r.queue_no for r in reqs], kinds)

    def _restored_counts(self, reqs: list[FlightRequest]) -> dict[uuid.UUID, int]:
        """Số lần mỗi yêu cầu đã được báo "đủ trở lại". Đưa vào khoá chống gửi trùng: hỏng lại cùng ngày vẫn phải báo khách."""
        past = self._dossier_history(reqs, ("dossier_restored",)) if self.notify else {}
        return {r.id: len(past.get(r.queue_no, [])) for r in reqs}

    def _tell_restored(self, now: dt.datetime, risky: set[uuid.UUID], **who) -> None:
        """Yêu cầu từng được báo "không còn đủ hồ sơ" mà nay đủ: báo khách, để thông báo mới nhất đúng với tình trạng hiện tại."""
        if not self.notify:
            return
        with self.sm() as s:
            q = select(RequestItem, FlightRequest).join(FlightRequest, RequestItem.request_id == FlightRequest.id).where(
                RequestItem.status.in_(("requested", "scheduled")), RequestItem.ends_at > now, FlightRequest.provisional.is_(False))
            for k, v in who.items():
                q = q.where(getattr(FlightRequest, k) == v)
            open_items: dict[uuid.UUID, tuple[FlightRequest, list[RequestItem]]] = {}
            for i, r in s.execute(q.order_by(RequestItem.starts_at)):
                open_items.setdefault(r.id, (r, []))[1].append(i)
        past = self._dossier_history([r for r, _ in open_items.values()], self._DOSSIER_KINDS)
        for r, its in open_items.values():
            last_id, last_kind = (past.get(r.queue_no) or [(None, "dossier_restored")])[-1]
            if last_kind == "dossier_restored" or r.id in risky:
                continue
            waiting = [i for i in its if i.status == "requested"]
            if waiting and not self._check(r, waiting, now=now).eligible:
                continue
            slots = ", ".join(f"{i.day:%d/%m/%Y} {item_label(i)}" for i in its if i.status == "scheduled")
            self._tell(r, "dossier_restored", f"Hồ sơ của {r.queue_no} đã đủ trở lại",
                       " ".join(([f"Khung {slots} vẫn giữ như đã xếp."] if slots else [])
                                + (["Khung đang chờ sẽ được xét ở kỳ xếp lịch 16:00."] if waiting else [])), dedup=f"restored:{last_id}")

    def _watch_waiting(self, actor: Actor, now: dt.datetime, **who) -> None:
        """Hồ sơ vừa đổi: số tạm đã đủ thì lên số chính thức ngay (khách khỏi phải bấm kiểm lại); yêu cầu đang chờ mà nay thiếu thì
        báo khách, không đợi kỳ xếp lịch."""
        with self.sm() as s:
            q = select(FlightRequest).where(FlightRequest.status.in_(("provisional", "queued", "partial")))
            for k, v in who.items():
                q = q.where(getattr(FlightRequest, k) == v)
            rows = [(r, list(s.scalars(select(RequestItem).where(RequestItem.request_id == r.id, RequestItem.status == "requested"))))
                    for r in s.scalars(q.order_by(FlightRequest.queue_at)).all()]
        restored = self._restored_counts([r for r, _ in rows])
        for r, its in rows:
            if not its or (r.hold_until and r.provisional and r.hold_until < now):
                continue
            elig = self._check(r, its, now=now)
            if r.provisional:
                if elig.eligible:
                    self.recheck(actor, r.id, now)
                continue
            if elig.eligible or all(m.rule == "OWNERSHIP" for m in elig.missing):
                continue  # khách bị tạm ngừng đã có thông báo riêng kèm lý do; khách không có gì để bổ sung
            sig = hashlib.sha256(json.dumps(sorted([m.rule, m.detail] for m in elig.missing), ensure_ascii=False).encode()).hexdigest()[:16]
            if self._tell(r, "dossier_incomplete", f"Yêu cầu {r.queue_no} đang chờ không còn đủ hồ sơ",
                          f"Thiếu: {self._missing_text(elig.missing)}. Chưa bổ sung đủ thì yêu cầu không được xếp lịch.",
                          dedup=f"wait:{r.id}:{now.astimezone(TZ).date()}:{sig}:{restored.get(r.id, 0)}"):
                with self.sm() as s:
                    for m in elig.missing:
                        s.add(BlockReason(request_id=r.id, stage="watch", rule=m.rule, detail=m.detail[:300]))
                    s.commit()

    @staticmethod
    def _only_suspended(missing: list[Missing]) -> bool:
        return bool(missing) and all(m.detail == CUSTOMER_SUSPENDED for m in missing)

    def _log_block(self, s: Session, actor: Actor, r: FlightRequest, stage: str, missing, item: RequestItem | None = None,
                   run_id: uuid.UUID | None = None) -> None:
        for m in missing:
            s.add(BlockReason(request_id=r.id, item_id=item and item.id, stage=stage, rule=m.rule, detail=m.detail[:300],
                              run_id=run_id))
        self.audit.record(actor, "scheduling.request.blocked", "rejected", target_type="flight_request", target_id=r.id,
                          detail={"queue_no": r.queue_no, "stage": stage, "item_id": item and str(item.id),
                                  "run_id": run_id and str(run_id), "missing": [m.as_dict() for m in missing]})
        if stage == "run" and self._only_suspended(missing):
            return  # khách không có gì để bổ sung, và đã có thông báo tạm ngừng kèm lý do; vẫn ghi lý do chặn và nhật ký ở trên
        titles = {"submit": "Hồ sơ chưa đủ, đã cấp số tạm", "recheck": "Hồ sơ vẫn chưa đủ", "run": "Chưa xếp lịch được do thiếu hồ sơ",
                  "final": "Khung bay bị huỷ ở lần xác nhận cuối"}
        self._tell(r, f"blocked_{stage}", f"{titles[stage]}: {r.queue_no}", self._missing_text(missing),
                   dedup=f"blocked:{stage}:{r.id}:{run_id or ''}:{item.id if item else ''}:{r.queue_no}")

    # --- nhận yêu cầu -----------------------------------------------------------------------------------------------
    def submit(self, actor: Actor, customer_id: uuid.UUID, *, aircraft_id: uuid.UUID, pilot_id: uuid.UUID, priority_group: int,
               bvlos: bool, block_ids: list[str], items: list[ItemIn], now: dt.datetime | None = None,
               kind: str = "corridor", extra_missing: list | None = None, priority_basis: str | None = None,
               touches: list[str] | None = None) -> tuple[FlightRequest, list]:
        """Nộp yêu cầu. `kind="area"` (bay khu vực, gọi từ b1.area sau khi đã kiểm vùng và giờ): mỗi khung là giờ tự khai
        (slot −1), khối là mã KV-… của vùng, không xét khung trong ngày và khối đang mở của hành lang; `touches` là các khối
        hành lang vùng đó chạm, để tính hạn mức tuần."""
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
        elif priority_group < 3 and len((priority_basis or "").strip()) < 5:  # nhóm khai được tính ngay nên phải có căn cứ để đối chiếu
            problems.append("khai nhóm ưu tiên 1 hoặc 2 phải nêu căn cứ (ít nhất 5 ký tự)")
        with self.sm() as s:
            ac, cu = s.get(Aircraft, aircraft_id), s.get(Customer, customer_id)
            if ac is None or cu is None or ac.customer_id != cu.id:
                problems.append("phương tiện không thuộc khách hàng")
            pi = s.get(Pilot, pilot_id)
            if pi is None or cu is None or pi.customer_id != cu.id:
                problems.append("người điều khiển không thuộc khách hàng")
        if problems:
            self.audit.record(actor, "scheduling.request.submit", "rejected", target_type="customer", target_id=customer_id,
                              detail={"problems": problems})
            raise RequestError("; ".join(problems))

        with self.sm() as s:
            r = FlightRequest(queue_at=now, customer_id=cu.id, customer_tier=cu.tier, aircraft_id=ac.id, uas_id=ac.uas_id,
                              pilot_id=pilot_id, priority_group=priority_group, bvlos=bvlos, block_ids=sorted(block_ids),
                              created_by=actor.id, provisional=True, status="provisional", queue_no="", kind=kind,
                              priority_basis=(priority_basis or "").strip()[:300] or None)
            its = []
            for i in sorted(items, key=lambda x: (x.day, x.slot, x.starts_at or now)):
                st, en = (i.starts_at, i.ends_at) if kind == "area" else slot_window(i.day, i.slot, p)
                its.append(RequestItem(day=i.day, slot=i.slot, starts_at=st, ends_at=en))
            if kind == "corridor":
                self._refuse_full_or_over_quota(s, actor, customer_id, its, block_ids, p)
            elif over := self.quota_problems(s, customer_id, "area", touches or [], its, p):
                self.audit.record(actor, "scheduling.request.submit", "rejected", target_type="customer", target_id=customer_id,
                                  detail={"problems": over})
                raise RequestError("; ".join(over))
            elig = self._check(r, its, now=now)
            elig.missing += extra_missing or []  # bay khu vực: thiếu phạm vi trên giấy phép bay (b1.area kiểm trước khi gọi)
            if elig.eligible:
                r.provisional, r.status, r.complete_at = False, "queued", now
                r.queue_no = self._next_no(s, self._prefix(r), now)
            else:
                # Hạn bổ sung: 3 ngày làm việc, nhưng không muộn hơn kỳ xếp lịch cuối trước ngày bay (khung tự chọn sau giờ chốt chỉ
                # còn Trưởng bộ phận duyệt tay được: hạn là giờ bay).
                last = max(its, key=lambda x: x.starts_at)
                cut = last_run_before(last.day, p)
                r.hold_until = min(add_workdays(now, p.provisional_hold_workdays, p), cut if cut > now else last.starts_at
                                   ).astimezone(dt.timezone.utc)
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

    def _refuse_full_or_over_quota(self, s: Session, actor: Actor, customer_id: uuid.UUID, its: list[RequestItem], block_ids: list[str],
                                   p: Params) -> None:
        """Khung đã kín, hoặc khách vượt hạn mức khung mỗi tuần: từ chối ngay khi nộp, nói rõ khung nào."""
        problems = []
        if taken := self._taken_slots(its, block_ids):
            problems.append("khung đã có chuyến khác giữ: " + ", ".join(f"{i.day:%d/%m/%Y} {item_label(i)}" for i in taken) + "; chọn khung khác")
        problems += self.quota_problems(s, customer_id, "corridor", block_ids, its, p)
        if problems:
            self.audit.record(actor, "scheduling.request.submit", "rejected", target_type="customer", target_id=customer_id,
                              detail={"problems": problems})
            raise RequestError("; ".join(problems))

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
            its = list(s.scalars(select(RequestItem).where(RequestItem.request_id == r.id, RequestItem.status == "requested")).all())
            elig = self._check(r, its, now=now)
            if elig.eligible:
                before = {"queue_no": r.queue_no, "status": r.status}
                r.provisional, r.status, r.complete_at = False, "queued", now
                r.temp_no, r.queue_no = r.queue_no, self._next_no(s, self._prefix(r), r.queue_at)
                s.commit()
                self.audit.record(actor, "scheduling.request.complete", target_type="flight_request", target_id=r.id,
                                  before=before, after={"queue_no": r.queue_no, "status": r.status})
                self._tell(r, "queued", f"Hồ sơ đã đủ, số chính thức {r.queue_no}",
                           f"Thay cho số tạm {r.temp_no}, giữ nguyên thời điểm đến ban đầu. Yêu cầu sẽ được xét ở kỳ xếp lịch 16:00.", dedup=f"queued:{r.id}")
            else:
                self._log_block(s, actor, r, "recheck", elig.missing)
                s.commit()
            return r, elig.missing

    def amend_area(self, actor: Actor, request_id: uuid.UUID, items: list[ItemIn], touches: list[str] | None = None) -> FlightRequest:
        """Bay khu vực: khách điều chỉnh giờ bay (vùng, trần do b1.area sửa) khi chưa có khung nào được xếp. Khung cũ huỷ với
        lý do AMENDED; giữ thời điểm đến và số thứ tự; yêu cầu quay lại chờ kỳ xếp lịch."""
        with self.sm() as s:
            r = s.get(FlightRequest, request_id, with_for_update=True)
            if r is None or r.kind != "area":
                raise RequestError("không có yêu cầu bay khu vực")
            old = list(s.scalars(select(RequestItem).where(RequestItem.request_id == r.id)).all())
            if r.status not in ("provisional", "queued", "not_scheduled") or any(i.status == "scheduled" for i in old):
                raise RequestError(f"chỉ điều chỉnh được khi chưa có khung nào được xếp (trạng thái: {STATUS_VI.get(r.status, r.status)}); "
                                   "đã xếp thì huỷ rồi nộp yêu cầu mới")
            new = [RequestItem(request_id=r.id, day=i.day, slot=-1, starts_at=i.starts_at, ends_at=i.ends_at)
                   for i in sorted(items, key=lambda x: x.starts_at)]
            if over := self.quota_problems(s, r.customer_id, "area", touches or [], new, self.params(), skip=r.id):
                raise RequestError("; ".join(over))
            before = {"status": r.status, "items": [[i.starts_at.isoformat(), i.ends_at.isoformat(), i.status] for i in old]}
            for i in old:
                if i.status in ("requested", "not_scheduled"):
                    i.status, i.last_reason = "cancelled", "AMENDED"
            s.add_all(new)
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
        self._tell(r, "expired", f"Số tạm {r.queue_no} hết hạn bổ sung hồ sơ", "Hồ sơ không được bổ sung trong hạn. Vui lòng nộp yêu cầu mới.", dedup=f"expired:{r.id}")

    def _release_open_items(self, s: Session, r: FlightRequest, reason: str, only: uuid.UUID | None = None) -> int:
        """Huỷ các khung chưa bay của yêu cầu. Khung đã bay hoặc đã qua giờ giữ nguyên lịch sử; đang có chuyến đã cho phép cất cánh
        hoặc đang bay thì không huỷ được gì (phải xử lý ở màn hình trực trước). Trả số khung đã huỷ."""
        now = _now()
        its = [i for i in s.scalars(select(RequestItem).where(RequestItem.request_id == r.id)).all()
               if i.status in ("requested", "scheduled") and only in (None, i.id)]
        state = {i.id: (self.ops.flight(i.flight_id) or {}).get("state") for i in its if i.flight_id}
        busy = [i for i in its if state.get(i.id) in ("cleared", "suspended", "airborne")]
        if busy:
            what = "đang bay" if any(state[i.id] == "airborne" for i in busy) else "đã được cho phép cất cánh"
            raise RequestError(f"chuyến {busy[0].day:%d/%m/%Y} {item_label(busy[0])} {what}, chưa huỷ được yêu cầu; liên hệ cán bộ trực ban")
        todo = [i for i in its if state.get(i.id) not in ("landed", "closed") and not (i.status == "scheduled" and i.ends_at <= now)]
        if its and not todo:
            raise RequestError("mọi khung của yêu cầu đã bay hoặc đã qua giờ, không còn gì để huỷ")
        for i in todo:
            if i.flight_id and self.ops.cancel_flight(i.flight_id) not in ("cancelled", "missing"):
                # Vừa được cho phép cất cánh ngay lúc huỷ: chuyến đó giữ nguyên lịch, các khung còn lại vẫn huỷ.
                self._tell(r, "cancel_kept", f"Không huỷ được {i.day:%d/%m/%Y} {item_label(i)} ({r.queue_no})",
                           "Chuyến vừa được cho phép cất cánh. Liên hệ cán bộ trực ban.", dedup=f"kept:{i.id}")
                continue
            was_scheduled = i.status == "scheduled"
            i.status, i.last_reason = "cancelled", reason
            if was_scheduled:
                self._tell_freed(s, r, i)
        return len(todo)

    def _tell_freed(self, s: Session, r: FlightRequest, item: RequestItem) -> None:
        """Khung đã xếp vừa trống lại: báo các khách từng mất đúng khung đó để nộp lại nếu còn cần. Không tự xếp thay khách."""
        rows = s.execute(select(RequestItem, FlightRequest).join(FlightRequest, RequestItem.request_id == FlightRequest.id).where(
            FlightRequest.id != r.id, FlightRequest.customer_id != r.customer_id, RequestItem.status == "not_scheduled",
            RequestItem.last_reason.in_(("BLOCK_TAKEN", "CORRIDOR_FULL", "AREA_TAKEN", "AIRSPACE_TAKEN", "AREA_FULL")),
            RequestItem.starts_at < item.ends_at, RequestItem.ends_at > item.starts_at, RequestItem.starts_at > _now())).all()
        for i, w in rows:
            if i.last_reason == "BLOCK_TAKEN" and not set(w.block_ids) & set(r.block_ids):
                continue
            self._tell(w, "slot_freed", f"Khung {i.day:%d/%m/%Y} {item_label(i)} vừa có chỗ trống ({w.queue_no})",
                       "Một chuyến cùng khung vừa bị huỷ. Yêu cầu cũ không tự được xếp lại: còn muốn bay thì đặt lịch lại sớm.",
                       dedup=f"freed:{i.id}:{item.id}")

    def cancel_item(self, actor: Actor, request_id: uuid.UUID, item_id: uuid.UUID) -> FlightRequest:
        """Khách bỏ một khung, giữ các khung còn lại của yêu cầu."""
        with self.sm() as s:
            _lock_schedule(s)
            r = s.get(FlightRequest, request_id, with_for_update=True)
            before = r.status
            if not self._release_open_items(s, r, "CUSTOMER_CANCELLED", only=item_id):
                raise RequestError("khung này không còn chờ hoặc đã xếp, không bỏ được")
            s.flush()
            r.status = settled_status(r, list(s.scalars(select(RequestItem).where(RequestItem.request_id == r.id)).all()))
            s.commit()
        self.audit.record(actor, "scheduling.request.cancel_item", target_type="flight_request", target_id=r.id,
                          before={"status": before}, after={"status": r.status}, detail={"item_id": str(item_id)})
        return r

    def cancel(self, actor: Actor, request_id: uuid.UUID) -> FlightRequest:
        with self.sm() as s:
            _lock_schedule(s)
            r = s.get(FlightRequest, request_id, with_for_update=True)
            before = r.status
            self._release_open_items(s, r, "CUSTOMER_CANCELLED")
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
                raise RequestError(f"yêu cầu đang ở trạng thái: {STATUS_VI.get(r.status, r.status)}, không duyệt được")
            if r.provisional and r.hold_until and r.hold_until < now:
                self._expire(s, actor, r)
                s.commit()
                raise RequestError(f"số tạm {r.queue_no} đã quá hạn bổ sung hồ sơ, yêu cầu hết hiệu lực; khách nộp yêu cầu mới")
            its = list(s.scalars(select(RequestItem).where(RequestItem.request_id == r.id, RequestItem.status == "requested")).all())
            if not [i for i in its if i.starts_at > now]:
                raise RequestError("yêu cầu không còn khung nào chờ xếp")
            elig = self._check(r, its, now=now)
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
                raise RequestError(f"yêu cầu đang ở trạng thái: {STATUS_VI.get(r.status, r.status)}")
            before = r.status
            self._release_open_items(s, r, "REJECTED")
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
                its = list(s.scalars(select(RequestItem).where(RequestItem.request_id == r.id, RequestItem.status == "requested")).all())
                elig = self._check(r, its, now=now)
                if elig.eligible:
                    r.provisional, r.status, r.complete_at = False, "queued", now
                    r.temp_no, r.queue_no = r.queue_no, self._next_no(s, self._prefix(r), r.queue_at)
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
                elig = self._check(r, its, now=now)
                if elig.eligible:
                    eligible_items += its
                    continue
                self._log_block(s, actor, r, "run", elig.missing, run_id=run_id)
                for i in its:
                    i.last_reason = "INELIGIBLE"
                    if i.day <= tomorrow:  # không còn kỳ xếp lịch nào trước khung này
                        i.status, i.decided_in_run = "not_scheduled", run_id
                        if self._only_suspended(elig.missing):  # mất khung thì vẫn phải báo
                            self._tell(r, "not_scheduled", f"Không xếp được {i.day:%d/%m/%Y} {item_label(i)} ({r.queue_no})",
                                       "Khách hàng đang bị tạm ngừng và đây là kỳ xếp lịch cuối trước khung bay.", dedup=f"suspended:{i.id}")
                    decisions.append({"queue_no": r.queue_no, "item_id": str(i.id), "day": str(i.day), "slot": i.slot,
                                      "decision": "blocked", "reason": [m.rule for m in elig.missing]})

            # 4. Chiếm chỗ hiện có, rồi xếp theo thứ tự ưu tiên.
            #    Hành lang: theo khung và khối (1 chuyến mỗi khối, 2 chuyến toàn hành lang). Bay khu vực: theo giờ tự khai, tách
            #    biệt 4 chiều với mọi chuyến đã xếp (b1.area). Chuyến hành lang cũng không được trùng giờ với vùng khu vực chạm khối.
            occupied: dict[tuple[dt.date, int], list[set]] = defaultdict(list)
            person: dict[uuid.UUID, object] = {}  # một người có thể được hai khách cùng khai: nhận ra bằng mã định danh thống nhất

            def who(pilot_id: uuid.UUID) -> object:
                if pilot_id not in person:
                    pi = s.get(Pilot, pilot_id)
                    person[pilot_id] = (pi and norm_id(pi.unified_id)) or pilot_id
                return person[pilot_id]

            placed: list[dict] = []  # mọi khung đã xếp: {queue_no, kind, block_ids, starts_at, ends_at}
            for i in s.scalars(select(RequestItem).where(RequestItem.status == "scheduled",
                                                         RequestItem.day >= (today if only else tomorrow))).all():
                rr = reqs.get(i.request_id) or s.get(FlightRequest, i.request_id)
                if i.slot >= 0:
                    occupied[(i.day, i.slot)].append(set(rr.block_ids))
                placed.append({"queue_no": rr.queue_no, "kind": rr.kind, "block_ids": rr.block_ids, "starts_at": i.starts_at,
                               "ends_at": i.ends_at, "aircraft_id": rr.aircraft_id, "person": who(rr.pilot_id)})
            # Hạn mức khung mỗi khách mỗi tuần trên một khối, tính trên khung đã xếp.
            held: dict[uuid.UUID, set] = {}
            for cid in {reqs[i.request_id].customer_id for i in eligible_items}:
                held[cid] = self._held(s, cid, [i.day for i in eligible_items], ("scheduled",), p)
            eligible_items.sort(key=lambda i: (order_key(reqs[i.request_id], now), i.day, i.slot, i.starts_at))
            inputs = [[reqs[i.request_id].queue_no, str(i.day), i.slot] for i in eligible_items]
            for i in eligible_items:
                r = reqs[i.request_id]
                blocks = set(r.block_ids)
                here = occupied[(i.day, i.slot)]
                lock = conflict = None
                counted = self._counted_blocks(r, p)
                mine = held[r.customer_id] | self._used(r.kind, counted, i, p)
                over_quota = any(sum(k[:2] == (week_of(i.day), b) for k in mine) > p.max_slots_per_customer_week for b in counted)
                # Một phương tiện, một người điều khiển chỉ ở một nơi mỗi lúc, dù chuyến kia ở khối khác hay bay khu vực.
                overlap = [x for x in placed if x["starts_at"] < i.ends_at and x["ends_at"] > i.starts_at]
                if busy := next((x for x in overlap if x["aircraft_id"] == r.aircraft_id), None):
                    reason, conflict = "AIRCRAFT_BUSY", busy["queue_no"]
                elif busy := next((x for x in overlap if x["person"] == who(r.pilot_id)), None):
                    reason, conflict = "PILOT_BUSY", busy["queue_no"]
                elif r.kind == "area":
                    mission = self.mission_conflict(counted, i.starts_at, i.ends_at) if self.mission_conflict and counted else None
                    same_time = [x for x in placed if x["kind"] == "area" and x["starts_at"] < i.ends_at and x["ends_at"] > i.starts_at]
                    conflict = self.area.conflict(r.block_ids, i.starts_at, i.ends_at, placed, p) if self.area else None
                    if self.area is None:
                        reason = "AREA_DISABLED"
                    elif mission:
                        reason = "MISSION_MODE"
                    elif over_quota:
                        reason = "QUOTA"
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
                    elif over_quota:
                        reason = "QUOTA"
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
                    self._tell(r, "not_scheduled", f"Không xếp được {i.day:%d/%m/%Y} {item_label(i)} ({r.queue_no})",
                               {"MISSION_MODE": "Hành lang đang phục vụ nhiệm vụ an ninh – quốc phòng trong vùng và khung giờ này.",
                                "BLOCK_CLOSED": "Khối chưa mở.", "CORRIDOR_FULL": "Hành lang đã đủ 2 chuyến trong khung này.",
                                "BLOCK_TAKEN": "Khối đã được xếp cho yêu cầu khác trong khung này.",
                                "QUOTA": f"Vượt mức tối đa {p.max_slots_per_customer_week} khung mỗi tuần trên {', '.join(b.replace('block-', 'Khối ') for b in counted)}"
                                         + (" (vùng bay chiếm khung của khối này)." if r.kind == "area" else "."),
                                "STATION_DOWN": f"{lock}. Không còn kỳ xếp lịch nào trước khung này.",
                                "AREA_TAKEN": f"Khối trùng giờ với vùng bay khu vực đã xếp ({conflict}).",
                                "AREA_FULL": f"Đã đủ {p.area_max_concurrent} chuyến bay khu vực đồng thời trong khung giờ này.",
                                "AIRSPACE_TAKEN": f"Vùng bay không tách biệt với chuyến đã xếp ({conflict}): "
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
                held[r.customer_id] = mine
                placed.append({"queue_no": r.queue_no, "kind": r.kind, "block_ids": r.block_ids, "starts_at": i.starts_at,
                               "ends_at": i.ends_at, "aircraft_id": r.aircraft_id, "person": who(r.pilot_id)})
                where = (f"vùng bay {r.block_ids[0]}" if r.kind == "area" else ", ".join(b.replace("block-", "Khối ") for b in r.block_ids))
                self._tell(r, "scheduled", f"Đã xếp lịch {i.day:%d/%m/%Y} {item_label(i)} ({r.queue_no})",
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
                                                         RequestItem.day >= (today if only else tomorrow),
                                                         RequestItem.request_id.in_(reqs.keys()) if only else true())).all():
                if sub_workdays(i.day, p.final_confirmation_workdays, p) > today:
                    continue
                r = reqs.get(i.request_id) or s.get(FlightRequest, i.request_id)
                elig = self._check(r, [i], stage="final")
                i.final_checked_at = now
                if elig.eligible:
                    continue
                self.ops.cancel_flight(i.flight_id)
                i.status, i.last_reason = "cancelled", "FINAL_CHECK_FAILED"
                self._tell_freed(s, r, i)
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
                if r.status != "cancelled":
                    r.status = settled_status(r, its)
                if any(i.status == "requested" for i in its) and r.complete_at and add_workdays(r.complete_at, p.scheduling_deadline_workdays, p) < now:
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
            waiting = s.scalars(self._waiting()).all()
        if r.id not in {w.id for w in waiting}:
            return None  # xếp được một phần, không còn khung nào chờ
        return 1 + sum(order_key(w, now) < order_key(r, now) for w in waiting)

    @staticmethod
    def _waiting():
        """Yêu cầu chính thức còn ít nhất một khung chờ xếp."""
        return select(FlightRequest).where(FlightRequest.status.in_(("queued", "partial")), select(RequestItem.id).where(
            RequestItem.request_id == FlightRequest.id, RequestItem.status == "requested").exists())

    def rivals(self, rows: list[FlightRequest], now: dt.datetime) -> dict[uuid.UUID, list[dict]]:
        """Với mỗi yêu cầu đang chờ: các yêu cầu đang chờ khác tranh cùng giờ và cùng khối, đứng trước hay sau theo thứ tự ưu tiên.
        Để Trưởng bộ phận biết trước khi duyệt tay."""
        by_id = {r.id: r for r in rows}
        with self.sm() as s:
            its = s.scalars(select(RequestItem).where(RequestItem.request_id.in_(by_id), RequestItem.status == "requested")
                            .order_by(RequestItem.starts_at)).all()
        out: dict[uuid.UUID, dict] = defaultdict(dict)
        for n, i in enumerate(its):
            for j in its[n + 1:]:
                if j.starts_at >= i.ends_at:
                    break  # đã sắp theo giờ bắt đầu
                a, b = by_id[i.request_id], by_id[j.request_id]
                if a.id == b.id or not set(a.block_ids) & set(b.block_ids):
                    continue
                for x, y, it in ((a, b, i), (b, a, j)):
                    out[x.id].setdefault(y.id, {"id": y.id, "queue_no": y.queue_no, "ahead": order_key(y, now) < order_key(x, now),
                                                "priority_group": y.priority_group, "customer_tier": y.customer_tier,
                                                "slots": []})["slots"].append(f"{it.day:%d/%m/%Y} {item_label(it)}")
        return {k: sorted(v.values(), key=lambda x: not x["ahead"]) for k, v in out.items()}

    def item_positions(self, r: FlightRequest, items: list[RequestItem]) -> dict[uuid.UUID, int]:
        """Vị trí của từng khung đang chờ: chỉ đếm yêu cầu đứng trước tranh cùng giờ và cùng khối (khu vực: cùng giờ)."""
        mine = [i for i in items if i.status == "requested"]
        if r.status not in ("queued", "partial") or not mine:
            return {}
        now = _now()
        with self.sm() as s:
            rows = s.execute(select(RequestItem, FlightRequest).join(FlightRequest, RequestItem.request_id == FlightRequest.id).where(
                FlightRequest.status.in_(("queued", "partial")), FlightRequest.kind == r.kind, FlightRequest.id != r.id,
                RequestItem.status == "requested", RequestItem.starts_at < max(i.ends_at for i in mine),
                RequestItem.ends_at > min(i.starts_at for i in mine))).all()
        ahead = [(x, w) for x, w in rows if order_key(w, now) < order_key(r, now)
                 and (r.kind == "area" or set(w.block_ids) & set(r.block_ids))]
        return {i.id: 1 + len({w.id for x, w in ahead if x.starts_at < i.ends_at and x.ends_at > i.starts_at}) for i in mine}

    def availability(self, start: dt.date, end: dt.date) -> list[dict]:
        p = self.params()
        with self.sm() as s:
            rows = s.execute(select(RequestItem, FlightRequest).join(FlightRequest, RequestItem.request_id == FlightRequest.id)
                             .where(RequestItem.day >= start, RequestItem.day <= end,
                                    RequestItem.status.in_(("scheduled", "requested")))).all()
        used: dict[tuple, dict] = defaultdict(lambda: {"scheduled_blocks": [], "waiting": 0, "flights": 0})
        areas = [{"queue_no": r.queue_no, "kind": "area", "block_ids": r.block_ids, "starts_at": i.starts_at, "ends_at": i.ends_at}
                 for i, r in rows if r.kind == "area" and i.status == "scheduled"]
        for it, r in rows:
            k = (it.day, it.slot)
            if it.status == "scheduled":
                used[k]["scheduled_blocks"] += r.block_ids
                used[k]["flights"] += 1
            else:
                used[k]["waiting"] += 1
        out = []
        d = start
        while d <= end:
            for slot in range(len(p.slot_starts)):
                u = used[(d, slot)]
                st, en = slot_window(d, slot, p)
                by_area = [b for b in p.open_blocks if self.area and self.area.conflict([b], st, en, areas, p)] if areas else []
                full = u["flights"] >= p.max_concurrent_corridor
                out.append({"day": str(d), "slot": slot, "starts_at": st, "ends_at": en,
                            "free_blocks": [b for b in p.open_blocks if not full and b not in by_area
                                            and u["scheduled_blocks"].count(b) < p.max_flights_per_block],
                            "area_blocks": by_area, "corridor_full": full,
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
