"""Thang dừng 3 cấp (F-07, AT-08) và nhiệm vụ an ninh – quốc phòng (F-08, AT-02).

- Cấp 1, dừng thiết bị: lệnh cho một chuyến.
- Cấp 2, dừng khối: lệnh cho mọi chuyến đang bay có kế hoạch qua khối hoặc đang ở trong khối; rút cho phép cất cánh của
  chuyến chưa bay; chặn cho phép cất cánh mới trong khối tới khi mở lại.
- Cấp 3, dừng toàn hành lang: như cấp 2 cho cả bốn khối.
Mở lại khối (cấp 2, 3) phải ghi văn bản xác nhận của Ban công tác liên ngành (Đặc tả F-07).

Nhiệm vụ an ninh – quốc phòng: huỷ mọi chuyến đã xếp trong vùng và khung giờ của nhiệm vụ, cấp quyền đặt lại cho yêu cầu
bị huỷ; lệnh hạ cánh cho mọi chuyến đang bay trong vùng (qua lệnh dừng cấp 2 hoặc 3); chặn xếp lịch mới trong vùng và khung
giờ (chế độ phục vụ nhiệm vụ).
"""
from __future__ import annotations

import datetime as dt
import logging
import threading
import time
import uuid
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from b1 import geo
from b1.audit.service import Actor
from b1.control.commands import KIND_TEXT, KINDS, CommandService, iso
from b1.control.models import Command, Counter, Mission, StopOrder

log = logging.getLogger("b1.control")
LEVEL_TEXT = {1: "dừng thiết bị", 2: "dừng khối", 3: "dừng toàn hành lang"}
SYSTEM = Actor(None, "system:b1", (), None)


class ControlError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def stop_out(x: StopOrder) -> dict:
    return {"id": str(x.id), "ref": x.ref, "level": x.level, "level_text": LEVEL_TEXT[x.level],
            "flight_id": x.flight_id and str(x.flight_id), "block_id": x.block_id, "action": x.action,
            "action_text": KIND_TEXT.get(x.action), "reason": x.reason, "mission_id": x.mission_id and str(x.mission_id),
            "issued_by": str(x.issued_by), "issued_by_label": x.issued_by_label, "issued_roles": x.issued_roles,
            "issued_at": iso(x.issued_at), "state": x.state, "command_ids": x.command_ids,
            "suspended_flight_ids": x.suspended_flight_ids, "lifted_at": iso(x.lifted_at),
            "lifted_by": x.lifted_by and str(x.lifted_by), "lift_confirmation": x.lift_confirmation}


def mission_out(m: Mission) -> dict:
    return {"id": str(m.id), "ref": m.ref, "request_reference": m.request_reference, "requesting_agency": m.requesting_agency,
            "block_ids": m.block_ids, "starts_at": iso(m.starts_at), "ends_at": iso(m.ends_at), "note": m.note, "state": m.state,
            "activated_by": str(m.activated_by), "activated_at": iso(m.activated_at), "stop_order_ids": m.stop_order_ids,
            "cancelled_flights": m.cancelled_flights, "ended_at": iso(m.ended_at), "ended_by": m.ended_by and str(m.ended_by)}


def _next_ref(s: Session, prefix: str, now: dt.datetime) -> str:
    from b1.scheduling.calendar import TZ
    key = f"{prefix}-{now.astimezone(TZ):%Y%m%d}"
    c = s.get(Counter, key, with_for_update=True)
    if c is None:
        c = Counter(key=key, last=0)
        s.add(c)
        s.flush()
    c.last += 1
    return f"{key}-{c.last:03d}"


class ControlService:
    def __init__(self, sm: sessionmaker[Session], settings, commands: CommandService, operations, airspace, scheduling,
                 monitor, audit, notify=None):
        self.sm, self.s, self.commands, self.ops, self.airspace = sm, settings, commands, operations, airspace
        self.scheduling, self.monitor, self.audit, self.notify = scheduling, monitor, audit, notify
        self.lock = threading.RLock()
        self._mission_lock = threading.RLock()  # kích hoạt nhiệm vụ và vòng định kỳ không cùng ra lệnh dừng hai lần
        self.listeners: list[Callable[[str, dict], None]] = []  # ("stop_order" | "mission" | "geofence", dữ liệu) → báo cáo sự cố
        self.area_touching = None  # b1.area: vùng bay khu vực chạm các khối hành lang (nhiệm vụ an ninh – quốc phòng)
        self._blocks: dict[str, dict] | None = None
        self._geofence_cmd: dict[uuid.UUID, float] = {}

    def _emit(self, kind: str, data: dict) -> None:
        for f in self.listeners:
            try:
                f(kind, data)
            except Exception:  # noqa: BLE001
                log.exception("báo sự cố lỗi")

    def blocks(self) -> dict[str, dict]:
        if self._blocks is None:
            # chỉ khối hành lang: vùng bay khu vực dừng theo chuyến (cấp 1) hoặc theo khối hành lang chạm vùng
            self._blocks = {b["id"]: b for b in self.airspace.state() if b.get("kind", "corridor") == "corridor"}
        return self._blocks

    # ---------- thang dừng ----------

    def targets(self, level: int, flight_id: uuid.UUID | None, block_id: str | None) -> tuple[list[dict], list[dict]]:
        """(chuyến đang bay phải nhận lệnh, chuyến đã cho phép chưa bay phải rút cho phép) theo cấp dừng."""
        now = _now()
        if level == 1:
            f = self.ops.flight(flight_id)
            if f is None:
                raise ControlError(404, "không có chuyến bay")
            if f["state"] == "airborne" or flight_id in self.monitor.live:
                return [f], []
            if f["state"] == "cleared":
                return [], [f]
            raise ControlError(409, f"chuyến đang ở trạng thái {f['state']}, không còn gì để dừng")
        blocks = None if level == 3 else [block_id]
        flying = {f["id"]: f for f in self.ops.affected(blocks, now - dt.timedelta(days=1), now + dt.timedelta(days=1),
                                                        ("airborne",))}
        if level == 2:  # thêm chuyến đang ở trong khối dù kế hoạch không qua khối (đi lệch)
            geom = self.blocks()[block_id]["geometry"]
            for fid, st in list(self.monitor.live.items()):
                if fid not in flying and st.get("state") == "airborne" and geo.in_polygon((st["lon"], st["lat"]), geom):
                    f = self.ops.flight(fid)
                    if f:
                        flying[fid] = f
        cleared = self.ops.affected(blocks, now - dt.timedelta(hours=1), now + dt.timedelta(days=2), ("cleared",))
        return list(flying.values()), cleared

    def issue_stop(self, actor: Actor, *, level: int, action: str, reason: str, flight_id: uuid.UUID | None = None,
                   block_id: str | None = None, mission_id: uuid.UUID | None = None, label: str | None = None) -> dict:
        if level not in (1, 2, 3):
            raise ControlError(400, "cấp dừng là 1, 2 hoặc 3")
        if action not in KINDS:
            raise ControlError(400, f"hành động là một trong {', '.join(KINDS)}")
        if level == 1 and flight_id is None:
            raise ControlError(400, "dừng thiết bị cần flight_id")
        if level == 2 and block_id not in self.blocks():
            raise ControlError(400, f"khối phải là một trong {', '.join(self.blocks())}")
        flying, cleared = self.targets(level, flight_id, block_id)
        now = _now()
        with self.lock, self.sm() as s:
            x = StopOrder(ref=_next_ref(s, "LD", now), level=level, flight_id=flight_id if level == 1 else None,
                          block_id=block_id if level == 2 else None, action=action, reason=reason[:500], mission_id=mission_id,
                          issued_by=actor.id, issued_by_label=(label or actor.label)[:200], issued_roles=list(actor.roles),
                          issued_at=now, state="active" if level > 1 else "done")  # cấp 1: xong khi đã gửi lệnh
            s.add(x)
            s.commit()
        scope = {1: f"chuyến {flying[0]['request_ref'] if flying else (cleared[0]['request_ref'] if cleared else flight_id)}",
                 2: f"khối {block_id}", 3: "toàn hành lang"}[level]
        why = f"Lệnh {x.ref} ({LEVEL_TEXT[level]}, {scope}): {reason}"
        # Chuyến đang có lệnh cùng loại chưa xong (ví dụ nhiệm vụ hai khối, chuyến qua cả hai) thì không lập lệnh trùng.
        already = [f for f in flying if (self.commands._load().get(f["id"]) or {}).get("kind") == action]
        cmds = [self.commands.issue(f, action, source="mission" if mission_id else "stop_order", reason=why, issued_by=actor.id,
                                    issued_by_label=x.issued_by_label, stop_order_id=x.id) for f in flying if f not in already]
        suspended = self.ops.suspend([f["id"] for f in cleared])
        with self.sm() as s:
            y = s.get(StopOrder, x.id, with_for_update=True)
            y.command_ids, y.suspended_flight_ids = [c["id"] for c in cmds], [str(i) for i in suspended]
            s.commit()
            out = stop_out(y)
        for f in flying + [c for c in cleared if c["id"] in suspended]:
            if self.notify and f.get("customer_id"):
                self.notify.notify(f["customer_id"], "stop_order", f"Lệnh dừng {x.ref}: {LEVEL_TEXT[level]}",
                                   f"{why}. " + (f"Phương tiện phải {KIND_TEXT[action]}." if f in flying else
                                                 "Cho phép cất cánh của chuyến bị rút lại."),
                                   ref=f.get("request_ref"), dedup_key=f"stop:{x.id}:{f['id']}")
        self.audit.record(actor, "control.stop.issue", target_type="stop_order", target_id=x.id, after=out,
                          detail={"flights_commanded": [str(f["id"]) for f in flying if f not in already],
                                  "already_commanded": [str(f["id"]) for f in already], "suspended": out["suspended_flight_ids"]})
        out["flights"] = [{"flight_id": str(f["id"]), "request_ref": f.get("request_ref"), "uas_id": f.get("uas_id")} for f in flying]
        self._emit("stop_order", out)
        return out

    def lift_stop(self, actor: Actor, stop_id: uuid.UUID, confirmation: dict | None, *, from_mission: bool = False) -> dict:
        """Mở lại khối, hành lang. Bắt buộc văn bản xác nhận của Ban công tác liên ngành (số văn bản, người xác nhận)."""
        with self.lock, self.sm() as s:
            x = s.get(StopOrder, stop_id, with_for_update=True)
            if x is None:
                raise ControlError(404, "không có lệnh dừng")
            if x.state != "active":
                raise ControlError(409, f"lệnh dừng đang ở trạng thái {x.state}")
            if x.mission_id and not from_mission:
                raise ControlError(409, "lệnh dừng của nhiệm vụ an ninh – quốc phòng chỉ gỡ khi kết thúc nhiệm vụ")
            conf = confirmation or {}
            if not (conf.get("reference") and conf.get("confirmed_by")):
                self.audit.record(actor, "control.stop.lift", "rejected", target_type="stop_order", target_id=x.id,
                                  detail={"reason": "thiếu văn bản xác nhận của Ban công tác liên ngành"})
                raise ControlError(409, "mở lại khối cần văn bản xác nhận của Ban công tác liên ngành (reference, confirmed_by)")
            before = stop_out(x)
            x.state, x.lifted_at, x.lifted_by = "lifted", _now(), actor.id
            x.lift_confirmation = {k: (v.isoformat() if isinstance(v, dt.datetime) else v) for k, v in conf.items()}
            s.commit()
            out = stop_out(x)
        back = self.ops.unsuspend([uuid.UUID(i) for i in x.suspended_flight_ids], f"lệnh dừng {x.ref} đã gỡ, cần cho phép lại")
        self.audit.record(actor, "control.stop.lift", target_type="stop_order", target_id=x.id, before=before, after=out,
                          detail={"flights_back_to_scheduled": [str(i) for i in back]})
        return out

    def stops_covering(self, block_ids: list[str]) -> list[dict]:
        with self.sm() as s:
            rows = s.scalars(select(StopOrder).where(StopOrder.state == "active", StopOrder.level > 1))
            return [stop_out(x) for x in rows if x.level == 3 or x.block_id in (block_ids or [])]

    def stops(self, active_only: bool = False, limit: int = 200) -> list[dict]:
        with self.sm() as s:
            q = select(StopOrder).order_by(StopOrder.issued_at.desc()).limit(limit)
            if active_only:
                q = q.where(StopOrder.state == "active")
            return [stop_out(x) for x in s.scalars(q)]

    def stop(self, stop_id: uuid.UUID) -> dict | None:
        with self.sm() as s:
            x = s.get(StopOrder, stop_id)
            return stop_out(x) if x else None

    # ---------- vượt rào địa lý (AT-07) ----------

    def on_breach(self, flight: dict, row: dict, message: str) -> dict | None:
        """Giám sát gọi khi chuyến ra ngoài ranh khối đang kích hoạt. B1 tự gửi lệnh theo phương án an toàn
        (mặc định hạ cánh) nếu phương tiện chưa tự quay về, hạ cánh."""
        action = self.s.geofence_auto_action
        if not action or flight.get("ct_session"):
            return None
        mode = str(row.get("mode") or "").upper()
        if any(m in mode for m in ("LAND", "RTL", "RETURN")):
            return None  # phương tiện đã tự xử lý (rào địa lý trên phương tiện)
        if not row.get("armed") or (row.get("alt_agl") is not None and row["alt_agl"] <= 0.5 and (row.get("ground_speed") or 0) <= 0.5):
            return None  # đã ở dưới đất
        last = self._geofence_cmd.get(flight["id"])
        if last is not None and time.monotonic() - last < self.s.geofence_command_cooldown_s:
            return None
        self._geofence_cmd[flight["id"]] = time.monotonic()
        cached = self.commands._load().get(flight["id"])
        if cached is not None and cached["kind"] in ("LAND", "RTL"):
            return None
        f = self.ops.flight(flight["id"]) or {"id": flight["id"], "uas_id": row.get("uas_id")}
        cmd = self.commands.issue(f, action, source="geofence", reason=f"Vượt rào địa lý: {message}", issued_by=None,
                                  issued_by_label="Hệ thống B1 (tự động khi vượt rào địa lý)")
        self.audit.record(SYSTEM, "control.geofence.command", target_type="flight", target_id=flight["id"],
                          detail={"command_id": cmd["id"], "action": action, "position": [row["lon"], row["lat"]],
                                  "t_source": iso(row["t_source"]), "message": message})
        self._emit("geofence", {"flight": {k: str(v) if isinstance(v, uuid.UUID) else v for k, v in f.items()
                                           if k in ("id", "request_ref", "uas_id")},
                                "command": cmd, "message": message, "t_source": iso(row["t_source"])})
        return cmd

    # ---------- nhiệm vụ an ninh – quốc phòng ----------

    def activate_mission(self, actor: Actor, *, request_reference: str, requesting_agency: str, block_ids: list[str] | None,
                         starts_at: dt.datetime, ends_at: dt.datetime, note: str | None = None) -> dict:
        allb = list(self.blocks())
        blocks = sorted(set(block_ids or allb))
        if not set(blocks) <= set(allb):
            raise ControlError(400, f"khối phải trong {', '.join(allb)}")
        if ends_at <= starts_at:
            raise ControlError(400, "giờ kết thúc phải sau giờ bắt đầu")
        with self._mission_lock:
            return self._activate_mission(actor, request_reference=request_reference, requesting_agency=requesting_agency,
                                          blocks=blocks, starts_at=starts_at, ends_at=ends_at, note=note)

    def _activate_mission(self, actor: Actor, *, request_reference: str, requesting_agency: str, blocks: list[str],
                          starts_at: dt.datetime, ends_at: dt.datetime, note: str | None) -> dict:
        now = _now()
        with self.lock, self.sm() as s:
            m = Mission(ref=_next_ref(s, "NV", now), request_reference=request_reference[:200],
                        requesting_agency=requesting_agency[:200], block_ids=blocks, starts_at=starts_at, ends_at=ends_at,
                        note=note, activated_by=actor.id, activated_at=now)
            s.add(m)
            s.commit()
        # 1. Huỷ mọi chuyến đã xếp, đã cho phép, bị rút cho phép trong vùng và khung giờ.
        # kể cả chuyến bay khu vực có vùng chạm các khối này (b1.area)
        extra = self.area_touching(blocks) if self.area_touching else []
        hit = self.ops.affected(blocks + extra, starts_at, ends_at, ("scheduled", "cleared", "suspended"))
        cancelled = []
        for f in hit:
            st = self.ops.cancel_flight(f["id"], from_states=("scheduled", "cleared", "suspended"))
            if st == "cancelled":
                cancelled.append({"flight_id": str(f["id"]), "queue_no": f["request_ref"], "state_before": f["state"],
                                  "starts_at": iso(f["starts_at"])})
        rebook = ends_at + dt.timedelta(days=self.s.mission_rebook_days)
        if cancelled and self.scheduling is not None:
            self.scheduling.release_for_mission(actor, [uuid.UUID(c["flight_id"]) for c in cancelled], m.ref, rebook)
        with self.sm() as s:
            y = s.get(Mission, m.id, with_for_update=True)
            y.cancelled_flights = cancelled
            s.commit()
        self.audit.record(actor, "control.mission.activate", target_type="mission", target_id=m.id, after=mission_out(y),
                          detail={"cancelled": len(cancelled)})
        # 2. Lệnh hạ cánh cho chuyến đang bay (nếu nhiệm vụ đã bắt đầu; chưa thì vòng kiểm định kỳ ra lệnh lúc bắt đầu).
        if starts_at <= now:
            self._mission_stops(actor, m.id)
        out = self.mission(m.id)
        self._emit("mission", out)
        return out

    def _mission_stops(self, actor: Actor, mission_id: uuid.UUID) -> None:
        with self._mission_lock:
            with self.sm() as s:
                m = s.get(Mission, mission_id)
            if m.stop_order_ids or m.state != "active":
                return
            self._issue_mission_stops(actor, m)

    def _issue_mission_stops(self, actor: Actor, m: Mission) -> None:
        mission_id = m.id
        why = f"Nhiệm vụ an ninh – quốc phòng {m.ref} theo {m.request_reference} ({m.requesting_agency})"
        if set(m.block_ids) == set(self.blocks()):
            ids = [self.issue_stop(actor, level=3, action="LAND", reason=why, mission_id=m.id)["id"]]
        else:
            ids = [self.issue_stop(actor, level=2, action="LAND", reason=why, block_id=b, mission_id=m.id)["id"] for b in m.block_ids]
        with self.sm() as s:
            y = s.get(Mission, mission_id, with_for_update=True)
            y.stop_order_ids = ids
            s.commit()

    def end_mission(self, actor: Actor, mission_id: uuid.UUID, confirmation: dict) -> dict:
        with self._mission_lock:
            return self._end_mission(actor, mission_id, confirmation)

    def _end_mission(self, actor: Actor, mission_id: uuid.UUID, confirmation: dict) -> dict:
        with self.sm() as s:
            m = s.get(Mission, mission_id)
            if m is None:
                raise ControlError(404, "không có nhiệm vụ")
            if m.state != "active":
                raise ControlError(409, f"nhiệm vụ đang ở trạng thái {m.state}")
        conf = confirmation or {}
        if not (conf.get("reference") and conf.get("confirmed_by")):
            raise ControlError(409, "kết thúc nhiệm vụ, mở lại khối cần văn bản xác nhận của Ban công tác liên ngành")
        for sid in m.stop_order_ids:
            x = self.stop(uuid.UUID(sid))
            if x and x["state"] == "active":
                self.lift_stop(actor, uuid.UUID(sid), conf, from_mission=True)
        with self.sm() as s:
            y = s.get(Mission, mission_id, with_for_update=True)
            y.state, y.ended_at, y.ended_by = "ended", _now(), actor.id
            s.commit()
        self.audit.record(actor, "control.mission.end", target_type="mission", target_id=mission_id, after=mission_out(y),
                          detail={"confirmation": conf})
        return self.mission(mission_id)

    def mission_conflict(self, block_ids: list[str], start: dt.datetime, end: dt.datetime) -> str | None:
        with self.sm() as s:
            for m in s.scalars(select(Mission).where(Mission.state == "active", Mission.starts_at < end, Mission.ends_at > start)):
                if set(m.block_ids) & set(block_ids or []):
                    return m.ref
        return None

    def missions(self, active_only: bool = False) -> list[dict]:
        with self.sm() as s:
            q = select(Mission).order_by(Mission.activated_at.desc()).limit(200)
            if active_only:
                q = q.where(Mission.state == "active")
            return [mission_out(m) for m in s.scalars(q)]

    def mission(self, mission_id: uuid.UUID) -> dict | None:
        with self.sm() as s:
            m = s.get(Mission, mission_id)
            return mission_out(m) if m else None

    def tick(self) -> None:
        """Nhiệm vụ tới giờ bắt đầu thì ra lệnh dừng; nhiệm vụ quá giờ kết thúc vẫn chờ người kết thúc (cần xác nhận)."""
        now = _now()
        with self.sm() as s:
            due = [m.id for m in s.scalars(select(Mission).where(Mission.state == "active", Mission.starts_at <= now,
                                                                   Mission.ends_at > now)) if not m.stop_order_ids]
        for mid in due:
            with self.sm() as s:
                m = s.get(Mission, mid)
            self._mission_stops(Actor(m.activated_by, "system:b1 (nhiệm vụ tới giờ)", (), None), mid)

    # ---------- số liệu theo kỳ (F-09) ----------

    def period_stats(self, since: dt.datetime, until: dt.datetime) -> dict:
        """Lệnh dừng theo cấp, lệnh tới phương tiện theo loại và trạng thái, nhiệm vụ an ninh – quốc phòng trong kỳ."""
        from b1.periodstats import count_by, in_period, seconds_stats
        with self.sm() as s:
            stops = count_by(s, StopOrder.level, in_period(StopOrder.issued_at, since, until))
            cw = in_period(Command.issued_at, since, until)
            cmd_kind = count_by(s, Command.kind, cw)
            cmd_state = count_by(s, Command.state, cw)
            acks = s.execute(select(Command.issued_at, Command.acked_at).where(cw, Command.acked_at.is_not(None))).all()
            missions = count_by(s, Mission.state, in_period(Mission.activated_at, since, until))
        return {"stop_orders": sum(stops.values()), "stop_orders_by_level": {f"cấp {k}": v for k, v in stops.items()},
                "commands": sum(cmd_kind.values()), "commands_by_kind": cmd_kind, "commands_by_state": cmd_state,
                "command_ack_time": seconds_stats([(b - a).total_seconds() for a, b in acks]),
                "missions": sum(missions.values())}
