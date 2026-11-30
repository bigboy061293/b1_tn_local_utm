"""Hồ sơ chuyến bay niêm phong (L8, F-10): gom dữ liệu qua API Python của các dịch vụ, đóng gói, lưu kho ghi một lần.

- B1 tự lập phiên bản 1 khi chuyến đã hạ cánh và không có mẫu mới trong `records_settle_s` giây; cán bộ lập thêm phiên
  bản khi cần (ví dụ có mẫu gửi bù muộn). Phiên bản cũ giữ nguyên.
- Niêm phong: SHA-256 của tệp ZIP và chữ ký JWS của B1 trên (mã gói, chuyến, phiên bản, sha256). Mỗi lần đọc gói, B1 băm
  lại và từ chối trả nếu khác (kho bị sửa).
- Báo cáo kết quả bay thử, phát lại dùng đúng một phiên bản gói (Mục 4.6: "phát lại đọc đúng gói mà báo cáo đã dùng").
"""
from __future__ import annotations

import datetime as dt
import hashlib
import logging
import threading
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from b1.audit.service import Actor
from b1.records import pack, replay
from b1.records.models import FlightRecord
from b1.records.storage import RecordStore

log = logging.getLogger(__name__)


class RecordError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(t: dt.datetime | None) -> str | None:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z") if t else None


def record_out(r: FlightRecord) -> dict:
    return {"id": str(r.id), "flight_id": str(r.flight_id), "version": r.version, "reason": r.reason, "created_at": _iso(r.created_at),
            "created_by": r.created_by and str(r.created_by), "created_by_label": r.created_by_label,
            "window_start": _iso(r.window_start), "window_end": _iso(r.window_end), "sample_count": r.sample_count,
            "storage": r.storage, "size": r.size, "sha256": r.sha256, "signature": r.signature,
            "files": [{k: f[k] for k in ("path", "media_type", "class", "rows", "bytes", "sha256")} for f in r.manifest["files"]]}


class RecordService:
    def __init__(self, sm: sessionmaker[Session], settings, store: RecordStore, signer, audit, *, operations, telemetry, monitor,
                 commands, control, incidents, surveillance):
        self.sm, self.s, self.store, self.signer, self.audit = sm, settings, store, signer, audit
        self.operations, self.telemetry, self.monitor, self.commands = operations, telemetry, monitor, commands
        self.control, self.incidents, self.surveillance = control, incidents, surveillance
        self.lock = threading.Lock()
        self._failed: dict[uuid.UUID, float] = {}
        self._done: set[uuid.UUID] = set()
        self._last_tick = 0.0
        self._replay: dict[uuid.UUID, dict] = {}
        self.listeners: list = []  # gọi với gói mới (dict), ví dụ lập nháp báo cáo kết quả bay thử

    # ---------- lập gói ----------

    def _gather(self, flight: dict) -> dict:
        fid = flight["id"]
        samples = self.telemetry.samples(fid)
        cmds = sorted(self.commands.list(flight_id=fid), key=lambda c: c["seq"])
        cids = {c["id"] for c in cmds}
        stops = [x for x in self.control.stops(limit=1000)
                 if x["flight_id"] == str(fid) or cids & set(x["command_ids"] or []) or str(fid) in (x["suspended_flight_ids"] or [])]
        incidents = [self.incidents.get(uuid.UUID(x["id"])) for x in self.incidents.list(limit=1000) if str(fid) in (x["flight_ids"] or [])]
        alerts = sorted(self.monitor.alerts(flight_id=fid, limit=5000), key=lambda a: a["raised_at"])
        if samples:
            start, end = samples[0].t_source - dt.timedelta(minutes=5), samples[-1].t_source + dt.timedelta(minutes=5)
        else:
            start, end = flight["starts_at"], flight["ends_at"]
        surv = {"rid": self.surveillance.records(("rid",), start, end, key=flight.get("uas_id")) if flight.get("uas_id") else [],
                "weather": self.surveillance.records(("weather",), start, end),
                "station_status": self.surveillance.records(("status",), start, end),
                "reconciliation": self.surveillance.reconciliation(fid)}
        targets = [str(fid), *cids, *(x["id"] for x in stops), *(x["id"] for x in incidents if x)]
        return {"samples": samples, "commands": cmds, "stop_orders": stops, "incidents": [x for x in incidents if x], "alerts": alerts,
                "surveillance": surv, "audit": self.audit.for_targets(targets), "clearance": self.operations.clearance(fid)}

    def build(self, actor: Actor, flight_id: uuid.UUID, reason: str) -> dict:
        flight = self.operations.flight(flight_id)
        if flight is None:
            raise RecordError(404, "không có chuyến bay")
        with self.lock:
            g = self._gather(flight)
            with self.sm() as s:
                version = (s.scalar(select(func.max(FlightRecord.version)).where(FlightRecord.flight_id == flight_id)) or 0) + 1
            rid, now = uuid.uuid4(), _now()
            data, manifest = pack.build(
                record_id=str(rid), version=version, reason=reason, generated_at=now, generated_by=actor.label, flight=flight,
                clearance=g["clearance"], samples=g["samples"], alerts=g["alerts"], commands=g["commands"],
                stop_orders=g["stop_orders"], incidents=g["incidents"], surveillance=g["surveillance"], audit=g["audit"],
                sources={"telemetry": "telemetry.sample", "alerts": "monitoring.alert", "commands": "control.command",
                         "stop_orders": "control.stop_order", "incidents": "incident.incident", "surveillance": "surveillance.record",
                         "audit": "audit.audit_log"})
            digest = hashlib.sha256(data).hexdigest()
            key = f"{flight_id}/v{version:03d}-{rid}.zip"
            self.store.put(key, data)
            sig = self.signer.sign({"typ": "b1.flight-record", "iss": "b1", "iat": int(now.timestamp()), "record_id": str(rid),
                                    "flight_id": str(flight_id), "version": version, "sha256": digest})
            w = manifest["window"]
            r = FlightRecord(id=rid, flight_id=flight_id, version=version, reason=reason[:300], created_at=now, created_by=actor.id,
                             created_by_label=actor.label[:200], sample_count=len(g["samples"]),
                             window_start=dt.datetime.fromisoformat(w["start"].replace("Z", "+00:00")) if w["start"] else None,
                             window_end=dt.datetime.fromisoformat(w["end"].replace("Z", "+00:00")) if w["end"] else None,
                             storage=self.store.name, storage_key=key, size=len(data), sha256=digest, manifest=manifest, signature=sig)
            with self.sm() as s:
                s.add(r)
                s.commit()
                out = record_out(r)
        self.audit.record(actor, "records.flight_record.create", target_type="flight_record", target_id=out["id"],
                          after={k: out[k] for k in ("flight_id", "version", "sha256", "size", "sample_count", "reason")})
        for fn in self.listeners:
            fn(out)
        return out

    # ---------- đọc, kiểm ----------

    def list(self, flight_id: uuid.UUID) -> list[dict]:
        with self.sm() as s:
            return [record_out(r) for r in s.scalars(select(FlightRecord).where(FlightRecord.flight_id == flight_id)
                                                      .order_by(FlightRecord.version))]

    def latest(self, flight_id: uuid.UUID) -> dict | None:
        items = self.list(flight_id)
        return items[-1] if items else None

    def get(self, record_id: uuid.UUID) -> dict | None:
        with self.sm() as s:
            r = s.get(FlightRecord, record_id)
            return record_out(r) if r else None

    def manifest(self, record_id: uuid.UUID) -> dict:
        with self.sm() as s:
            r = s.get(FlightRecord, record_id)
            if r is None:
                raise RecordError(404, "không có gói hồ sơ")
            return r.manifest

    def blob(self, record_id: uuid.UUID) -> tuple[dict, bytes]:
        """Tệp ZIP đã kiểm mã băm. Kho bị sửa thì báo lỗi, không trả dữ liệu sai."""
        with self.sm() as s:
            r = s.get(FlightRecord, record_id)
            if r is None:
                raise RecordError(404, "không có gói hồ sơ")
            out, key, digest = record_out(r), r.storage_key, r.sha256
        data = self.store.get(key)
        if hashlib.sha256(data).hexdigest() != digest:
            log.error("gói hồ sơ %s sai mã băm", record_id)
            raise RecordError(409, "gói hồ sơ trong kho không khớp mã băm đã niêm phong")
        return out, data

    def recent(self, limit: int = 50) -> list[dict]:
        """Gói mới nhất của mỗi chuyến, chuyến lập gần đây trước (danh sách chọn chuyến để phát lại)."""
        with self.sm() as s:
            sub = select(FlightRecord.flight_id, func.max(FlightRecord.version).label("v")).group_by(FlightRecord.flight_id).subquery()
            q = (select(FlightRecord).join(sub, (FlightRecord.flight_id == sub.c.flight_id) & (FlightRecord.version == sub.c.v))
                 .order_by(FlightRecord.created_at.desc()).limit(limit))
            out = []
            for r in s.scalars(q):
                d = record_out(r)
                d["request_ref"], d["uas_id"] = r.manifest["flight"].get("request_ref"), r.manifest["flight"].get("uas_id")
                d["duration_s"] = (r.window_end - r.window_start).total_seconds() if r.window_start and r.window_end else None
                out.append(d)
            return out

    def replay(self, record_id: uuid.UUID) -> dict:
        """Dữ liệu phát lại từ đúng gói này (mã băm đã kiểm). Giữ 8 gói gần nhất trong bộ nhớ."""
        with self.lock:
            hit = self._replay.pop(record_id, None)
            if hit is not None:
                self._replay[record_id] = hit
                return hit
        r, data = self.blob(record_id)
        out = replay.build(r, data)
        with self.lock:
            self._replay[record_id] = out
            while len(self._replay) > 8:
                self._replay.pop(next(iter(self._replay)))
        return out

    def verify(self, record_id: uuid.UUID) -> dict:
        with self.sm() as s:
            r = s.get(FlightRecord, record_id)
            if r is None:
                raise RecordError(404, "không có gói hồ sơ")
            out, key, digest = record_out(r), r.storage_key, r.sha256
        try:
            data = self.store.get(key)
        except FileNotFoundError:
            return {"id": out["id"], "ok": False, "stored": False, "sha256_ok": False, "signature_ok": False, "files": []}
        actual = hashlib.sha256(data).hexdigest()
        try:
            claims = self.signer.verify(out["signature"])
            sig_ok = claims.get("sha256") == digest and claims.get("record_id") == out["id"] and claims.get("version") == out["version"]
        except Exception:  # noqa: BLE001
            sig_ok = False
        inner = pack.verify_zip(data) if actual == digest else {"ok": False, "files": []}
        return {"id": out["id"], "ok": actual == digest and sig_ok and inner["ok"], "stored": True, "sha256": digest,
                "sha256_actual": actual, "sha256_ok": actual == digest, "signature_ok": sig_ok, "files": inner["files"]}

    def retention_stats(self, cutoff: dt.datetime | None) -> dict:
        with self.sm() as s:
            n, oldest = s.execute(select(func.count(), func.min(FlightRecord.created_at))).one()
            due = s.scalar(select(func.count()).select_from(FlightRecord).where(FlightRecord.created_at < cutoff)) if cutoff else None
        return {"store": "records.flight_record", "rows": n, "oldest": oldest, "due": due}

    def sealed_flights(self, flight_ids: list[uuid.UUID]) -> set[uuid.UUID]:
        """Chuyến đã có gói hồ sơ niêm phong (kiểm mã băm trong kho cho phiên bản mới nhất)."""
        out = set()
        for fid in flight_ids:
            r = self.latest(fid)
            if r is None:
                continue
            try:
                self.blob(uuid.UUID(r["id"]))
                out.add(fid)
            except (RecordError, FileNotFoundError):
                log.error("chuyến %s: gói hồ sơ không kiểm được, giữ dữ liệu gốc", fid)
        return out

    # ---------- tự lập sau hạ cánh ----------

    def tick(self) -> None:
        """Gọi theo vòng kiểm định kỳ; thực chạy tối đa mỗi 5 giây."""
        if not self.s.records_auto:
            return
        now = _now()
        if now.timestamp() - self._last_tick < 5.0:
            return
        self._last_tick = now.timestamp()
        for f in self.operations.in_states(("landed",)):
            fid = f["id"]
            if fid in self._done or self._failed.get(fid, 0) > now.timestamp() - 300:
                continue
            with self.sm() as s:
                if s.scalar(select(FlightRecord.id).where(FlightRecord.flight_id == fid).limit(1)) is not None:
                    self._done.add(fid)
                    continue
            last = self.telemetry.samples(fid, limit=1, newest=True)
            if last and (now - last[0].t_ingest).total_seconds() < self.s.records_settle_s:
                continue
            try:
                self.build(Actor(None, "system:b1"), fid, "tự lập sau hạ cánh")
                self._done.add(fid)
            except Exception:  # noqa: BLE001
                self._failed[fid] = now.timestamp()
                log.exception("lập gói hồ sơ chuyến %s lỗi", fid)
