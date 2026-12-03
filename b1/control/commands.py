"""Lệnh tới phương tiện: gửi, xác nhận, kiểm thi hành bằng telemetry.

B1 không điều khiển phương tiện trực tiếp. Vũ chốt ngày 30/11/2026: lệnh đi song song qua trạm điều khiển của khách (các
kênh I-07 dưới đây) và qua thiết bị Network Remote ID gắn trên phương tiện (I-10, b1/netrid); xem docs/stop-ladder-and-incidents.md.
- HTTPS: khách hỏi vòng dài `GET /telemetry/v1/flights/{id}/commands`, xác nhận bằng `POST …/commands/{cid}/ack`;
- MQTT: B1 đăng `b1/v1/commands/{flightId}` (QoS 1), khách đăng xác nhận lên `b1/v1/commands/{flightId}/ack`;
- MAVLink v2: B1 gửi COMMAND_LONG (NAV_LAND, NAV_RETURN_TO_LAUNCH, DO_PAUSE_CONTINUE) tới địa chỉ UDP của phương tiện, có
  ký nếu chuyến dùng khoá ký; phương tiện trả COMMAND_ACK.

Lệnh HTTPS, MQTT mang chữ ký JWS (ES256) của B1 để trạm điều khiển kiểm nguồn gốc bằng khoá ở /v1/signing-keys.
Xác nhận của khách chưa đủ: B1 chỉ coi lệnh đã thi hành khi telemetry cho thấy (đổi chế độ, hạ độ cao, quay về, đứng yên).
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
from b1.control.models import Command

log = logging.getLogger("b1.control")
KINDS = ("HOLD", "RTL", "LAND")
OPEN = ("issued", "sent", "acknowledged", "executing")
KIND_TEXT = {"HOLD": "dừng tại chỗ (lơ lửng)", "RTL": "quay về điểm cất cánh", "LAND": "hạ cánh ngay tại chỗ"}
# MAV_CMD tương ứng (common.xml).
MAV_CMD = {"LAND": 21, "RTL": 20, "HOLD": 193}
MAV_CMD_KIND = {v: k for k, v in MAV_CMD.items()}


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def iso(t: dt.datetime | None) -> str | None:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z") if t else None


def command_out(c: Command) -> dict:
    return {"id": str(c.id), "seq": c.seq, "flight_id": str(c.flight_id), "uas_id": c.uas_id, "kind": c.kind,
            "kind_text": KIND_TEXT.get(c.kind), "source": c.source, "stop_order_id": c.stop_order_id and str(c.stop_order_id),
            "reason": c.reason, "issued_by": c.issued_by and str(c.issued_by), "issued_by_label": c.issued_by_label,
            "issued_at": iso(c.issued_at), "expires_at": iso(c.expires_at), "state": c.state, "sends": c.sends,
            "sent_at": iso(c.sent_at), "acked_at": iso(c.acked_at), "ack_channel": c.ack_channel, "ack_result": c.ack_result,
            "ack_detail": c.ack_detail, "executing_at": iso(c.executing_at), "completed_at": iso(c.completed_at),
            "evidence": c.evidence, "closed_reason": c.closed_reason,
            "latency_s": {"ack": _dt(c.issued_at, c.acked_at), "executing": _dt(c.issued_at, c.executing_at),
                          "completed": _dt(c.issued_at, c.completed_at)}}


def wire(c: Command) -> dict:
    """Dạng gửi cho trạm điều khiển của khách."""
    return {"commandId": str(c.id), "seq": c.seq, "flightId": str(c.flight_id), "uasId": c.uas_id, "command": c.kind,
            "reason": c.reason, "issuedAt": iso(c.issued_at), "expiresAt": iso(c.expires_at), "signature": c.signature}


def _dt(a: dt.datetime | None, b: dt.datetime | None) -> float | None:
    return round((b - a).total_seconds(), 3) if a and b else None


class CommandError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


# Ai xác nhận lệnh, theo kênh: I-07 là trạm điều khiển của khách; I-10 là thiết bị Network Remote ID trên phương tiện.
SOURCE_LABEL = {"https": "trạm điều khiển của khách", "mqtt": "trạm điều khiển của khách", "mavlink": "trạm điều khiển của khách",
                "netrid": "thiết bị Network Remote ID trên phương tiện"}


class CommandService:
    def __init__(self, sm: sessionmaker[Session], settings, signer, monitor, audit):
        self.sm, self.s, self.signer, self.monitor, self.audit = sm, settings, signer, monitor, audit
        self.lock = threading.RLock()
        self.cond = threading.Condition(self.lock)
        self.pushers: dict[str, object] = {}  # "mqtt" | "mavlink" → đối tượng có send(command_wire, kind, flight_id) -> str|None
        self._open: dict[uuid.UUID, dict] | None = None  # chuyến → lệnh đang mở (mới nhất), để kiểm thi hành theo từng mẫu
        self._last_push: dict[uuid.UUID, float] = {}
        self.listeners: list[Callable[[str, dict], None]] = []  # báo sự cố khi lệnh quá hạn

    # ---------- phát lệnh ----------

    def attach(self, name: str, pusher) -> None:
        self.pushers[name] = pusher

    def _load(self) -> dict[uuid.UUID, dict]:
        if self._open is None:
            with self.sm() as s:
                rows = s.scalars(select(Command).where(Command.state.in_(OPEN)).order_by(Command.seq))
                self._open = {c.flight_id: self._cache(c) for c in rows}
        return self._open

    def _drop(self, flight_id: uuid.UUID, cid: uuid.UUID) -> None:
        """Bỏ lệnh khỏi bộ nhớ đệm chỉ khi đó vẫn là lệnh đang mở của chuyến: mẫu telemetry đọc lệnh cũ ngay trước khi có
        lệnh mới (thang dừng cấp 3 đè cấp 1) không được làm mất lệnh mới."""
        if self._load().get(flight_id, {}).get("id") == cid:
            self._open.pop(flight_id, None)

    @staticmethod
    def _cache(c: Command, ref: dict | None = None) -> dict:
        return {"id": c.id, "kind": c.kind, "state": c.state, "issued_at": c.issued_at, "ref": ref or c.evidence.get("at_issue") or {},
                "acked": c.acked_at is not None, "executing": c.executing_at is not None}

    def issue(self, flight: dict, kind: str, *, source: str, reason: str, issued_by: uuid.UUID | None, issued_by_label: str,
              stop_order_id: uuid.UUID | None = None) -> dict:
        """Lập và phát một lệnh cho chuyến. Lệnh cũ chưa xong của cùng chuyến bị thay (superseded)."""
        if kind not in KINDS:
            raise CommandError(400, f"lệnh phải là một trong {', '.join(KINDS)}")
        now = _now()
        live = self.monitor.live.get(flight["id"]) or {}
        at_issue = {k: live.get(k) for k in ("lat", "lon", "alt_agl", "ground_speed", "mode", "t_source", "home")}
        with self.lock:
            opened = self._load()
            with self.sm() as s:
                for old in s.scalars(select(Command).where(Command.flight_id == flight["id"], Command.state.in_(OPEN))):
                    old.state, old.closed_reason = "superseded", "có lệnh mới hơn cho chuyến"
                cid = uuid.uuid4()
                exp = now + dt.timedelta(seconds=self.s.command_ttl_s)
                payload = {"typ": "b1.command", "id": str(cid), "flight_id": str(flight["id"]), "uas_id": flight.get("uas_id") or "",
                           "command": kind, "reason": reason, "issued_at": iso(now), "expires_at": iso(exp),
                           "issuer": issued_by_label}
                c = Command(id=cid, flight_id=flight["id"], uas_id=flight.get("uas_id") or "", customer_id=flight.get("customer_id"),
                            kind=kind, source=source, stop_order_id=stop_order_id, reason=reason[:500], issued_by=issued_by,
                            issued_by_label=issued_by_label[:200], issued_at=now, expires_at=exp, payload=payload,
                            signature=self.signer.sign({"iss": "b1", "iat": int(now.timestamp()), **payload}),
                            evidence={"at_issue": at_issue})
                s.add(c)
                s.commit()
                opened[c.flight_id] = self._cache(c, at_issue)
            self.cond.notify_all()
        self._push(c)
        out = command_out(c)
        self._log(Actor(issued_by, issued_by_label or "system:b1"), "control.command.issue", c, after=out)
        return out

    def _log(self, actor: Actor, action: str, c: Command, outcome: str = "ok", **kw) -> None:
        """Nhật ký kiểm toán cho từng lệnh: lập, xác nhận, thi hành xong hoặc thất bại. Ghi sau khi nhả khoá."""
        try:
            self.audit.record(actor, action, outcome, target_type="command", target_id=c.id,
                              detail={"flight_id": str(c.flight_id), "uas_id": c.uas_id, "command": c.kind, "state": c.state,
                                      **kw.pop("detail", {})}, **kw)
        except Exception:  # noqa: BLE001  nhật ký lỗi không chặn lệnh dừng
            log.exception("ghi nhật ký lệnh lỗi")

    def _push(self, c: Command) -> None:
        """Phát qua MQTT, MAVLink (nếu chuyến có kênh đó). HTTPS là khách hỏi vòng nên không cần đẩy."""
        msg = wire(c)
        sends = []
        for name, p in list(self.pushers.items()):
            try:
                detail = p.send(msg, c.kind, c.flight_id)
            except Exception as e:  # noqa: BLE001  một kênh hỏng không chặn kênh khác
                log.info("gửi lệnh qua %s lỗi: %s", name, e)
                continue
            if detail:
                sends.append({"channel": name, "at": iso(_now()), "detail": detail})
        self._last_push[c.id] = time.monotonic()
        if sends:
            self._mark_sent(c.id, sends)

    def _mark_sent(self, cid: uuid.UUID, sends: list[dict]) -> None:
        with self.lock, self.sm() as s:
            c = s.get(Command, cid, with_for_update=True)
            if c is None:
                return
            c.sends = [*c.sends, *sends][-50:]
            if c.sent_at is None:
                c.sent_at = dt.datetime.fromisoformat(sends[0]["at"].replace("Z", "+00:00"))
                if c.state == "issued":
                    c.state = "sent"
            s.commit()

    # ---------- kênh HTTPS ----------

    def poll(self, flight_id: uuid.UUID, after: int = 0, wait_s: float = 0.0) -> list[dict]:
        """Lệnh đang mở của chuyến có seq > after. Chờ tối đa wait_s giây nếu chưa có (hỏi vòng dài)."""
        deadline = time.monotonic() + max(0.0, min(wait_s, 25.0))
        while True:
            with self.sm() as s:
                rows = list(s.scalars(select(Command).where(Command.flight_id == flight_id, Command.seq > after,
                                                            Command.state.in_(OPEN)).order_by(Command.seq)))
            if rows or time.monotonic() >= deadline:
                break
            with self.cond:
                self.cond.wait(timeout=min(0.5, max(0.0, deadline - time.monotonic())))
        out = [wire(c) for c in rows]
        for c in rows:
            if not any(x["channel"] == "https" for x in c.sends):
                self._mark_sent(c.id, [{"channel": "https", "at": iso(_now()), "detail": "khách lấy qua hỏi vòng"}])
        return out

    # ---------- kênh I-10 (thiết bị Network Remote ID) ----------

    def open_for_uas(self, uas_id: str, after: int = 0, wait_s: float = 0.0) -> list[dict]:
        """Lệnh đang mở cho một UAS ID (mọi chuyến) có seq > after, cũ trước. Chờ tối đa wait_s giây nếu chưa có."""
        deadline = time.monotonic() + max(0.0, min(wait_s, 25.0))
        while True:
            with self.sm() as s:
                rows = list(s.scalars(select(Command).where(Command.uas_id == uas_id, Command.seq > after, Command.state.in_(OPEN))
                                      .order_by(Command.seq)))
            if rows or time.monotonic() >= deadline:
                return [command_out(c) for c in rows]
            with self.cond:
                self.cond.wait(timeout=min(0.5, max(0.0, deadline - time.monotonic())))

    def mark_sent(self, cid: uuid.UUID, channel: str, detail: str) -> None:
        self._mark_sent(cid, [{"channel": channel, "at": iso(_now()), "detail": detail}])

    # ---------- xác nhận ----------

    def ack(self, command_id: uuid.UUID, channel: str, result: str, detail: str | None = None,
            flight_id: uuid.UUID | None = None) -> dict:
        if result not in ("accepted", "rejected"):
            raise CommandError(400, "result phải là accepted hoặc rejected")
        now = _now()
        with self.lock, self.sm() as s:
            c = s.get(Command, command_id, with_for_update=True)
            if c is None or (flight_id is not None and c.flight_id != flight_id):
                raise CommandError(404, "không có lệnh này cho chuyến")
            if c.acked_at is None and c.state in OPEN:
                c.acked_at, c.ack_channel, c.ack_result, c.ack_detail = now, channel, result, (detail or "")[:300] or None
                if result == "rejected":
                    c.state, c.closed_reason = "rejected", f"{SOURCE_LABEL.get(channel, SOURCE_LABEL['https'])} từ chối lệnh"
                elif c.state in ("issued", "sent"):
                    c.state = "acknowledged"
                if c.sent_at is None:  # xác nhận tới trước khi B1 ghi được lần gửi (MQTT rất nhanh)
                    c.sent_at = now
                s.commit()
                cached = self._load().get(c.flight_id)
                if cached and cached["id"] == c.id:
                    cached["acked"], cached["state"] = True, c.state
                    if c.state == "rejected":
                        self._load().pop(c.flight_id, None)
                if result == "rejected":
                    self._alert(c, "COMMAND_REJECTED", f"Trạm điều khiển từ chối lệnh {c.kind}: {detail or 'không nêu lý do'}")
                else:
                    self.monitor.resolve_condition(c.flight_id, "COMMAND_UNACKED", None)
                logged = True
            else:
                logged = False
            out = command_out(c)
        if logged:
            self._log(Actor(None, f"{channel}:{SOURCE_LABEL.get(channel, SOURCE_LABEL['https'])}"), "control.command.ack", c,
                      "ok" if result == "accepted" else "rejected", detail={"channel": channel, "result": result, "detail": detail})
        return out

    def ack_mavlink(self, flight_id: uuid.UUID, mav_cmd: int, mav_result: int) -> dict | None:
        """COMMAND_ACK của MAVLink: ứng với lệnh đang mở cùng loại của chuyến."""
        kind = MAV_CMD_KIND.get(mav_cmd)
        cached = self._load().get(flight_id)
        if kind is None or cached is None or cached["kind"] != kind:
            return None
        ok = mav_result in (0, 5)  # MAV_RESULT_ACCEPTED, MAV_RESULT_IN_PROGRESS
        return self.ack(cached["id"], "mavlink", "accepted" if ok else "rejected", None if ok else f"MAV_RESULT {mav_result}")

    # ---------- kiểm thi hành bằng telemetry ----------

    def observe(self, flight_id: uuid.UUID, row: dict) -> None:
        """Gọi với từng mẫu telemetry thời gian thực. Rẻ khi chuyến không có lệnh mở."""
        if not self._open and self._open is not None:
            return
        cached = self._load().get(flight_id)
        if cached is None:
            return
        kind, mode = cached["kind"], str(row.get("mode") or "").upper()
        ref = cached["ref"] or {}
        gs, vs, agl = row.get("ground_speed") or 0.0, row.get("vertical_speed") or 0.0, row.get("alt_agl")
        landed = (not row.get("armed")) or (agl is not None and agl <= 0.5 and gs <= 0.5)
        executing = completed = False
        why = ""
        if kind == "HOLD":
            if any(m in mode for m in ("LOITER", "POSHOLD", "BRAKE", "HOLD")) or gs <= 1.0:
                executing = completed = True
                why = f"chế độ {mode}, tốc độ {gs:.1f} m/s"
        elif kind == "LAND":
            ref_agl = ref.get("alt_agl")
            if "LAND" in mode or vs <= -0.3 or (ref_agl is not None and agl is not None and ref_agl - agl >= 1.5) or landed:
                executing, why = True, f"chế độ {mode}, tốc độ thẳng đứng {vs:.1f} m/s, cao {agl if agl is None else round(agl, 1)} m"
            completed = landed
        elif kind == "RTL":
            home = ref.get("home")
            toward = False
            if home and gs > 1.0:
                brg = geo.bearing_deg((row["lon"], row["lat"]), (home[0], home[1]))
                toward = abs((row.get("track", 0.0) - brg + 180) % 360 - 180) <= 45
            if "RTL" in mode or "RETURN" in mode or toward or landed:
                executing, why = True, f"chế độ {mode}, hướng bay {row.get('track')}°"
            completed = landed
        if not executing or (cached["executing"] and not completed):
            return
        with self.lock, self.sm() as s:
            c = s.get(Command, cached["id"], with_for_update=True)
            if c is None or c.state not in OPEN:
                self._drop(flight_id, cached["id"])
                return
            ev = {"t_source": iso(row["t_source"]), "t_receive": iso(row["t_receive"]), "lat": row["lat"], "lon": row["lon"],
                  "alt_agl": agl, "ground_speed": gs, "vertical_speed": vs, "mode": mode, "why": why}
            if c.executing_at is None:
                c.executing_at = row["t_source"]
                c.evidence = {**c.evidence, "executing": ev}
                c.state = "executing"
                cached["executing"] = True
                self.monitor.resolve_condition(c.flight_id, "COMMAND_NOT_EXECUTED", None)
            if completed:
                c.completed_at, c.state = row["t_source"], "completed"
                c.evidence = {**c.evidence, "completed": ev}
                self._drop(flight_id, c.id)
            s.commit()
        if completed:
            self._log(Actor(None, "system:b1"), "control.command.completed", c, detail={"evidence": ev})

    # ---------- kiểm định kỳ ----------

    def tick(self) -> None:
        """Gửi lại lệnh chưa được xác nhận (MQTT, MAVLink, mỗi giây); báo khi quá hạn xác nhận hoặc chưa thấy thi hành."""
        now, mono = _now(), time.monotonic()
        opened = dict(self._load())
        if not opened:
            return
        with self.sm() as s:
            rows = list(s.scalars(select(Command).where(Command.id.in_([v["id"] for v in opened.values()]))))
        for c in rows:
            age = (now - c.issued_at).total_seconds()
            if c.state not in OPEN:
                self._drop(c.flight_id, c.id)
                continue
            if now >= c.expires_at:
                self._close(c.id, "failed", "hết hạn lệnh mà chưa thấy thi hành xong")
                continue
            if c.acked_at is None and mono - self._last_push.get(c.id, 0) >= self.s.command_resend_s:
                self._push(c)
            if c.acked_at is None and age > self.s.command_ack_timeout_s:
                self._alert(c, "COMMAND_UNACKED", f"Lệnh {c.kind} chưa được trạm điều khiển xác nhận sau {age:.0f} giây: "
                                                  "gọi điện cho người điều khiển")
            if c.executing_at is None and age > self.s.command_exec_timeout_s:
                self._alert(c, "COMMAND_NOT_EXECUTED", f"Chưa thấy phương tiện thi hành lệnh {c.kind} sau {age:.0f} giây")

    def _close(self, cid: uuid.UUID, state: str, why: str) -> None:
        with self.lock, self.sm() as s:
            c = s.get(Command, cid, with_for_update=True)
            if c is None or c.state not in OPEN:
                return
            c.state, c.closed_reason = state, why
            s.commit()
            self._drop(c.flight_id, c.id)
        self._log(Actor(None, "system:b1"), f"control.command.{state}", c, "ok" if state != "failed" else "error",
                  detail={"why": why})
        if state == "failed":
            self._alert(c, "COMMAND_NOT_EXECUTED", f"Lệnh {c.kind} hết hạn: {why}")

    def cancel_for_stop(self, stop_order_id: uuid.UUID, why: str) -> int:
        with self.lock, self.sm() as s:
            rows = list(s.scalars(select(Command).where(Command.stop_order_id == stop_order_id, Command.state.in_(OPEN))))
            for c in rows:
                c.state, c.closed_reason = "cancelled", why
                self._drop(c.flight_id, c.id)
            s.commit()
            return len(rows)

    def _alert(self, c: Command, kind: str, message: str) -> None:
        from b1.monitoring.rules import Condition
        if self.monitor.is_open(c.flight_id, kind, None):
            return
        self.monitor.raise_condition(Condition(kind, "critical", message, data={"command_id": str(c.id), "command": c.kind}),
                                     c.flight_id, None, _now())
        for f in self.listeners:
            try:
                f(kind, command_out(c))
            except Exception:  # noqa: BLE001
                log.exception("báo lệnh quá hạn lỗi")

    # ---------- đọc ----------

    def list(self, *, flight_id: uuid.UUID | None = None, stop_order_id: uuid.UUID | None = None,
             ids: list[uuid.UUID] | None = None, open_only: bool = False, limit: int = 500) -> list[dict]:
        with self.sm() as s:
            q = select(Command).order_by(Command.seq.desc()).limit(limit)
            if flight_id:
                q = q.where(Command.flight_id == flight_id)
            if stop_order_id:
                q = q.where(Command.stop_order_id == stop_order_id)
            if ids is not None:
                q = q.where(Command.id.in_(ids))
            if open_only:
                q = q.where(Command.state.in_(OPEN))
            return [command_out(c) for c in s.scalars(q)]

    def get(self, command_id: uuid.UUID) -> dict | None:
        with self.sm() as s:
            c = s.get(Command, command_id)
            return command_out(c) if c else None

