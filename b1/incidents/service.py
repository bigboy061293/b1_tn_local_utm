"""Báo cáo sự cố (F-09: trong 05–10 phút).

B1 tự lập bản nháp ngay khi có sự cố (lệnh dừng, nhiệm vụ an ninh – quốc phòng, tự gửi lệnh khi vượt rào địa lý, lệnh không
được xác nhận hoặc không thi hành), từ dữ liệu đã có: lệnh và ba mốc của từng lệnh, cảnh báo, vị trí cuối, người ra lệnh.
Bản nháp được làm mới tới khi ký. Người trực (Cán bộ an toàn bay trực ban, Trưởng bộ phận) bổ sung diễn biến và ký trước
phút thứ 10; B1 nhắc lúc phút thứ 8 và báo quá hạn lúc phút thứ 10. Bản ký có SHA-256 và chữ ký ES256 của B1, cơ quan quản
lý đọc qua API chỉ đọc.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from b1.audit.service import Actor
from b1.control.commands import iso
from b1.incidents.models import Counter, Incident

log = logging.getLogger("b1.incidents")
LIMITS = [
    "Mốc thời gian theo đồng hồ nguồn (phương tiện) và đồng hồ B1; độ chính xác đồng bộ thời gian chưa đo tại hiện trường.",
    "Vị trí theo GNSS của phương tiện, không có radar kiểm chứng; hệ thống chỉ thấy giao thông hợp tác.",
    "\"Đã thi hành\" là kết luận từ telemetry của phương tiện (chế độ bay, độ cao, hướng), không phải quan sát trực tiếp.",
]
KIND_TEXT = {"stop_order": "Lệnh dừng", "mission": "Nhiệm vụ an ninh – quốc phòng", "geofence": "Vượt rào địa lý",
             "command_failure": "Lệnh không được xác nhận hoặc không thi hành", "manual": "Sự cố do người trực ghi"}


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _canon(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode()


def incident_out(x: Incident, full: bool = True) -> dict:
    d = {"id": str(x.id), "ref": x.ref, "kind": x.kind, "kind_text": KIND_TEXT.get(x.kind), "severity": x.severity,
         "title": x.title, "started_at": iso(x.started_at), "flight_ids": x.flight_ids, "links": x.links,
         "draft_at": iso(x.draft_at), "due_at": iso(x.due_at), "state": x.state, "signed_by": x.signed_by and str(x.signed_by),
         "signed_at": iso(x.signed_at), "record_sha256": x.record_sha256,
         "draft_after_s": round((x.draft_at - x.started_at).total_seconds(), 1) if x.draft_at else None,
         "signed_after_s": round((x.signed_at - x.started_at).total_seconds(), 1) if x.signed_at else None}
    if full:
        d.update({"draft": x.draft, "narrative": x.narrative, "record": x.record, "signature": x.signature})
    return d


class IncidentError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


class IncidentService:
    def __init__(self, sm: sessionmaker[Session], settings, control, commands, monitor, operations, signer, audit):
        self.sm, self.s, self.control, self.commands, self.monitor = sm, settings, control, commands, monitor
        self.ops, self.signer, self.audit = operations, signer, audit

    # ---------- mở sự cố ----------

    def on_control(self, kind: str, data: dict) -> None:
        """Nhận sự kiện của thang dừng, nhiệm vụ, vượt rào địa lý."""
        if kind == "stop_order":
            if data.get("mission_id"):
                return  # thuộc báo cáo của nhiệm vụ
            fl = [f["flight_id"] for f in data.get("flights", [])] + data.get("suspended_flight_ids", [])
            scope = ""
            if data.get("block_id"):
                scope = f" (Khối {str(data['block_id']).rsplit('-', 1)[-1]})"
            elif data.get("level") == 1 and data.get("flights"):
                scope = f" (chuyến {data['flights'][0].get('request_ref') or data['flights'][0]['flight_id']})"
            self.open("stop_order", "critical", f"Lệnh {data['ref']}: {data['level_text']}{scope}, {data.get('action_text') or data['action']}",
                      started_at=data["issued_at"],
                      flight_ids=fl, links={"stop_order_ids": [data["id"]], "command_ids": data.get("command_ids", [])})
        elif kind == "mission":
            stops = [self.control.stop(uuid.UUID(i)) for i in data.get("stop_order_ids", [])]
            cmds = [c for x in stops if x for c in x["command_ids"]]
            fl = [c["flight_id"] for c in data.get("cancelled_flights", [])]
            fl += [c["flight_id"] for c in self.commands.list(ids=[uuid.UUID(i) for i in cmds])] if cmds else []
            self.open("mission", "critical", f"Nhiệm vụ an ninh – quốc phòng {data['ref']} ({', '.join(data['block_ids'])})",
                      started_at=data["activated_at"], flight_ids=fl,
                      links={"mission_id": data["id"], "stop_order_ids": data.get("stop_order_ids", []), "command_ids": cmds})
        elif kind == "geofence":
            fid = data["flight"]["id"]
            self.open("geofence", "critical", f"Vượt rào địa lý: chuyến {data['flight'].get('request_ref') or fid}",
                      started_at=data["t_source"] or iso(_now()), flight_ids=[fid],
                      links={"command_ids": [data["command"]["id"]]}, dedup_flight=fid)

    def on_command(self, kind: str, cmd: dict) -> None:
        """Lệnh không được xác nhận, bị từ chối, không thi hành: ghi vào sự cố của lệnh, chưa có thì mở mới."""
        with self.sm() as s:
            rows = list(s.scalars(select(Incident).where(Incident.state == "draft")))
        for x in rows:
            if cmd["id"] in x.links.get("command_ids", []) or (cmd.get("stop_order_id") and
                                                                 cmd["stop_order_id"] in x.links.get("stop_order_ids", [])):
                with self.sm() as s:
                    y = s.get(Incident, x.id, with_for_update=True)
                    y.links = {**y.links, "failures": [*y.links.get("failures", []), {"kind": kind, "command_id": cmd["id"],
                                                                                      "at": iso(_now())}]}
                    s.commit()
                self.refresh(x.id)
                return
        self.open("command_failure", "critical", f"Lệnh {cmd['kind']} cho chuyến {cmd['flight_id']}: {kind}",
                  started_at=cmd["issued_at"], flight_ids=[cmd["flight_id"]],
                  links={"command_ids": [cmd["id"]], "failures": [{"kind": kind, "command_id": cmd["id"], "at": iso(_now())}]})

    def open(self, kind: str, severity: str, title: str, *, started_at, flight_ids: list, links: dict,
             dedup_flight: str | None = None, actor: Actor | None = None) -> dict:
        start = started_at if isinstance(started_at, dt.datetime) else dt.datetime.fromisoformat(str(started_at).replace("Z", "+00:00"))
        now = _now()
        with self.sm() as s:
            if dedup_flight:  # cùng chuyến, cùng loại, bản nháp trong 10 phút: gộp
                for x in s.scalars(select(Incident).where(Incident.kind == kind, Incident.state == "draft",
                                                          Incident.started_at > now - dt.timedelta(minutes=10))):
                    if dedup_flight in x.flight_ids:
                        x.links = {**x.links, "command_ids": sorted(set(x.links.get("command_ids", []) + links.get("command_ids", [])))}
                        s.commit()
                        return self.refresh(x.id)
            from b1.scheduling.calendar import TZ
            key = f"SC-{start.astimezone(TZ):%Y%m%d}"
            c = s.get(Counter, key, with_for_update=True)
            if c is None:
                c = Counter(key=key, last=0)
                s.add(c)
                s.flush()
            c.last += 1
            x = Incident(ref=f"{key}-{c.last:03d}", kind=kind, severity=severity, title=title[:300], started_at=start,
                         flight_ids=sorted({str(f) for f in flight_ids}), links=links,
                         due_at=start + dt.timedelta(seconds=self.s.incident_sign_due_s))
            s.add(x)
            s.commit()
        self.audit.record(actor or Actor(None, "system:b1", (), None), "incident.open", target_type="incident", target_id=x.id,
                          detail={"ref": x.ref, "kind": kind, "title": title})
        return self.refresh(x.id)

    # ---------- bản nháp ----------

    def build(self, x: Incident) -> dict:
        cmd_ids = [uuid.UUID(i) for i in x.links.get("command_ids", [])]
        cmds = sorted(self.commands.list(ids=cmd_ids), key=lambda c: c["issued_at"]) if cmd_ids else []
        stops = [y for y in (self.control.stop(uuid.UUID(i)) for i in x.links.get("stop_order_ids", [])) if y]
        mission = self.control.mission(uuid.UUID(x.links["mission_id"])) if x.links.get("mission_id") else None
        flights, alerts = [], []
        since = x.started_at - dt.timedelta(minutes=2)
        for fid in x.flight_ids:
            f = self.ops.flight(uuid.UUID(fid))
            live = self.monitor.live.get(uuid.UUID(fid)) or {}
            if f:
                flights.append({"flight_id": fid, "request_ref": f["request_ref"], "uas_id": f["uas_id"], "state": f["state"],
                                "block_ids": f["block_ids"], "last_position": {k: live.get(k) for k in
                                                                               ("lat", "lon", "alt_agl", "km", "lateral_m", "t_source")}
                                if live else None})
            for a in self.monitor.alerts(flight_id=uuid.UUID(fid), limit=100):
                if a["raised_at"] and a["raised_at"] >= iso(since):
                    alerts.append({k: a[k] for k in ("kind", "severity", "message", "raised_at", "t_source", "state")})
        timeline = []
        for st in stops:
            timeline.append({"at": st["issued_at"], "event": f"{st['ref']}: {st['level_text']} ({st['action_text']}) do "
                                                            f"{st['issued_by_label']} ra lệnh. Lý do: {st['reason']}"})
        if mission:
            timeline.append({"at": mission["activated_at"], "event": f"Kích hoạt nhiệm vụ {mission['ref']} theo "
                                                                     f"{mission['request_reference']} ({mission['requesting_agency']}); "
                                                                     f"huỷ {len(mission['cancelled_flights'])} chuyến đã xếp"})
        for c in cmds:
            timeline.append({"at": c["issued_at"], "event": f"Lệnh {c['kind']} cho {c['uas_id']}: {c['state']}" +
                             (f"; xác nhận sau {c['latency_s']['ack']} s qua {c['ack_channel']}" if c["acked_at"] else "; chưa xác nhận") +
                             (f"; thi hành sau {c['latency_s']['executing']} s" if c["executing_at"] else "; chưa thấy thi hành") +
                             (f"; xong sau {c['latency_s']['completed']} s" if c["completed_at"] else "")})
        for a in alerts:
            timeline.append({"at": a["raised_at"], "event": f"Cảnh báo {a['kind']} ({a['severity']}): {a['message']}"})
        for fl in x.links.get("failures", []):
            timeline.append({"at": fl["at"], "event": f"{fl['kind']} cho lệnh {fl['command_id']}"})
        timeline.sort(key=lambda e: e["at"] or "")
        done = sum(1 for c in cmds if c["completed_at"])
        return {
            "ref": x.ref, "kind": x.kind, "kind_text": KIND_TEXT.get(x.kind), "title": x.title, "severity": x.severity,
            "started_at": iso(x.started_at), "generated_at": iso(_now()),
            "summary": (f"{KIND_TEXT.get(x.kind)}. {len(flights)} chuyến liên quan; {len(cmds)} lệnh tới phương tiện, "
                        f"{sum(1 for c in cmds if c['acked_at'])} đã xác nhận, {sum(1 for c in cmds if c['executing_at'])} đã thi hành, "
                        f"{done} đã xong."),
            "flights": flights, "stop_orders": stops, "mission": mission,
            "commands": [{k: c[k] for k in ("id", "flight_id", "uas_id", "kind", "state", "issued_at", "acked_at", "ack_channel",
                                            "executing_at", "completed_at", "latency_s", "issued_by_label")} for c in cmds],
            "alerts": alerts, "timeline": timeline, "measurement_limits": LIMITS,
        }

    def refresh(self, incident_id: uuid.UUID) -> dict:
        with self.sm() as s:
            x = s.get(Incident, incident_id, with_for_update=True)
            if x is None:
                raise IncidentError(404, "không có sự cố")
            if x.state == "draft":
                x.draft = json.loads(_canon(self.build(x)))
                if x.draft_at is None:
                    x.draft_at = _now()
                s.commit()
            return incident_out(x)

    # ---------- ký ----------

    def sign(self, actor: Actor, incident_id: uuid.UUID, narrative: str, signer_info: dict) -> dict:
        self.refresh(incident_id)
        now = _now()
        with self.sm() as s:
            x = s.get(Incident, incident_id, with_for_update=True)
            if x.state != "draft":
                raise IncidentError(409, "báo cáo đã ký")
            record = {"type": "b1.incident_report", "ref": x.ref, "draft": x.draft, "narrative": narrative,
                      "signer": signer_info, "signed_at": iso(now), "due_at": iso(x.due_at), "late": now > x.due_at}
            digest = hashlib.sha256(_canon(record)).hexdigest()
            x.record, x.record_sha256, x.narrative = json.loads(_canon(record)), digest, narrative
            x.signature = self.signer.sign({"iss": "b1", "iat": int(now.timestamp()), "sha256": digest, "record": x.record})
            x.state, x.signed_by, x.signed_at = "submitted", actor.id, now
            s.commit()
            out = incident_out(x)
        self.monitor.resolve_condition(None, "INCIDENT_REPORT_DUE", x.ref)
        self.audit.record(actor, "incident.sign", target_type="incident", target_id=x.id,
                          detail={"ref": x.ref, "sha256": digest, "late": record["late"]})
        return out

    # ---------- nhắc hạn ----------

    def tick(self) -> None:
        from b1.monitoring.rules import Condition
        now = _now()
        with self.sm() as s:
            rows = list(s.scalars(select(Incident).where(Incident.state == "draft")))
        for x in rows:
            left = (x.due_at - now).total_seconds()
            if left <= self.s.incident_remind_before_s:
                sev = "critical" if left <= 0 else "warning"
                msg = (f"Báo cáo sự cố {x.ref} quá hạn ký {(-left) / 60:.0f} phút" if left <= 0
                       else f"Báo cáo sự cố {x.ref} cần ký trong {left / 60:.0f} phút")
                self.monitor.raise_condition(Condition("INCIDENT_REPORT_DUE", sev, msg, subject=x.ref,
                                                       data={"incident_id": str(x.id), "due_at": iso(x.due_at)}), None)

    # ---------- đọc ----------

    def list(self, state: str | None = None, limit: int = 100) -> list[dict]:
        with self.sm() as s:
            q = select(Incident).order_by(Incident.started_at.desc()).limit(limit)
            if state:
                q = q.where(Incident.state == state)
            return [incident_out(x, full=False) for x in s.scalars(q)]

    def get(self, incident_id: uuid.UUID) -> dict:
        with self.sm() as s:
            x = s.get(Incident, incident_id)
            if x is None:
                raise IncidentError(404, "không có sự cố")
        return self.refresh(incident_id) if x.state == "draft" else incident_out(x)

    # ---------- số liệu theo kỳ (F-09) ----------

    def period_stats(self, since: dt.datetime, until: dt.datetime) -> dict:
        """Sự cố trong kỳ theo loại; số báo cáo đã gửi và gửi đúng hạn 10 phút."""
        from b1.periodstats import count_by, in_period
        with self.sm() as s:
            w = in_period(Incident.started_at, since, until)
            by_kind = count_by(s, Incident.kind, w)
            rows = s.execute(select(Incident.ref, Incident.kind, Incident.severity, Incident.title, Incident.started_at,
                                    Incident.state, Incident.signed_at, Incident.due_at).where(w).order_by(Incident.started_at)).all()
        submitted = [r for r in rows if r.state == "submitted"]
        return {"incidents": len(rows), "incidents_by_kind": by_kind, "submitted": len(submitted),
                "submitted_on_time": sum(1 for r in submitted if r.signed_at and r.signed_at <= r.due_at),
                "items": [{"ref": r.ref, "kind": r.kind, "severity": r.severity, "title": r.title,
                           "started_at": r.started_at.isoformat(timespec="seconds"), "state": r.state} for r in rows]}
