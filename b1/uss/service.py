"""Ý định bay F3548 cho các chuyến B1: dựng, gửi DSS, đổi trạng thái, kết thúc.

Vòng đồng bộ (`tick`, gọi theo vòng kiểm định kỳ) so chuyến bay của B1 với ý định bay đã gửi, rồi gửi phần chênh lệch. Nhờ vậy
lớp quy tắc (xếp lịch, cho phép cất cánh, thang dừng) không phải gọi DSS, và DSS tạm mất thì lần sau gửi lại.

| Chuyến B1 | Ý định bay |
|---|---|
| scheduled, suspended | Accepted |
| cleared, airborne | Activated |
| landed, closed, cancelled, hoặc đã quá giờ kết thúc | xoá khỏi DSS (Ended) |

- **Không gian:** mỗi khối của chuyến là một Volume4D: đa giác khối co vào trong `B1_USS_INSET_M` (bước 1: hai khối liền nhau
  chung cạnh), tầng khai thác đổi sang WGS84 bằng hằng số địa hình và geoid tạm (`B1_TERRAIN_ELEV_M`, `B1_GEOID_UNDULATION_M`).
- **Thời gian:** khung giờ đã xếp của chuyến.
- **Khoá (`key`):** OVN của mọi ý định khác trong vùng, lấy ngay trước khi gửi, để DSS nhận là B1 đã biết các ý định đó.
- **Đăng ký:** DSS tạo đăng ký ngầm cho mỗi ý định (`new_subscription`); USS khác thay đổi ý định trong vùng thì DSS báo B1.
- **Thông báo:** DSS trả danh sách USS đã đăng ký vùng; B1 gửi chi tiết ý định cho từng USS (`POST /uss/v1/operational_intents`).
"""
from __future__ import annotations

import datetime as dt
import logging
import threading
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from b1 import geo
from b1.audit.service import SYSTEM
from b1.uss.dss import DssClient, DssError
from b1.uss.models import OperationalIntent

log = logging.getLogger(__name__)

WANT = {"scheduled": "Accepted", "suspended": "Accepted", "cleared": "Activated", "airborne": "Activated"}
ACTIVE_FLIGHT_STATES = tuple(WANT)
OVN_HIDDEN = "Available from USS"


def _t(x: dt.datetime) -> dict:
    return {"value": x.astimezone(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"), "format": "RFC3339"}


class UssService:
    def __init__(self, sm: sessionmaker[Session], settings, *, operations, airspace, audit, dss: DssClient | None = None):
        self.sm, self.s, self.operations, self.airspace, self.audit = sm, settings, operations, airspace, audit
        self.dss = dss or DssClient(settings)
        self.lock = threading.Lock()
        self._last_tick = 0.0

    # ---------- dựng ý định ----------

    def to_w84(self, value: float, ref: str) -> float:
        if ref == "AGL":
            return value + self.s.terrain_elev_m + self.s.geoid_undulation_m
        if ref in ("AMSL", "MSL"):
            return value + self.s.geoid_undulation_m
        return value  # W84

    def volumes(self, flight: dict) -> list[dict]:
        ext = self.airspace.block_extents()
        out = []
        for bid in flight["block_ids"]:
            b = ext.get(bid)
            if b is None:
                raise ValueError(f"không có khối {bid}")
            g = b["geometry"]
            ring = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
            pts = geo.inset_ring(ring, self.s.uss_inset_m)
            out.append({"volume": {"outline_polygon": {"vertices": [{"lat": round(la, 7), "lng": round(lo, 7)} for lo, la in pts]},
                                   "altitude_lower": {"value": round(self.to_w84(b["floor_m"], b["floor_ref"]), 1), "reference": "W84",
                                                      "units": "M"},
                                   "altitude_upper": {"value": round(self.to_w84(b["ceiling_m"], b["ceiling_ref"]), 1),
                                                      "reference": "W84", "units": "M"}},
                        "time_start": _t(flight["starts_at"]), "time_end": _t(flight["ends_at"])})
        return out

    @staticmethod
    def bounding(volumes: list[dict]) -> dict:
        """Một Volume4D bao mọi volume (để hỏi DSS các ý định trong vùng)."""
        verts = [v for x in volumes for v in x["volume"]["outline_polygon"]["vertices"]]
        lats, lngs = [v["lat"] for v in verts], [v["lng"] for v in verts]
        lo = min(x["volume"]["altitude_lower"]["value"] for x in volumes)
        hi = max(x["volume"]["altitude_upper"]["value"] for x in volumes)
        return {"volume": {"outline_polygon": {"vertices": [
                    {"lat": min(lats), "lng": min(lngs)}, {"lat": min(lats), "lng": max(lngs)},
                    {"lat": max(lats), "lng": max(lngs)}, {"lat": max(lats), "lng": min(lngs)}]},
                    "altitude_lower": {"value": lo, "reference": "W84", "units": "M"},
                    "altitude_upper": {"value": hi, "reference": "W84", "units": "M"}},
                "time_start": min((x["time_start"] for x in volumes), key=lambda t: t["value"]),
                "time_end": max((x["time_end"] for x in volumes), key=lambda t: t["value"])}

    # ---------- gửi DSS ----------

    def _put(self, oi: OperationalIntent, state: str, volumes: list[dict]) -> dict:
        others = [x for x in self.dss.query_oirs(self.bounding(volumes)) if x["id"] != str(oi.id)]
        params = {"extents": volumes, "key": [k for k in (self._ovn_of(x) for x in others) if k], "state": state,
                  "uss_base_url": self.s.uss_base_url}
        if oi.subscription_id:
            params["subscription_id"] = oi.subscription_id
        else:
            params["new_subscription"] = {"uss_base_url": self.s.uss_base_url, "notify_for_constraints": False}
        res = self.dss.put_oir(str(oi.id), params, oi.ovn)
        ref = res["operational_intent_reference"]
        oi.ovn, oi.version, oi.dss_state, oi.state, oi.volumes = ref["ovn"], int(ref.get("version", 0)), ref["state"], state, volumes
        oi.subscription_id = ref.get("subscription_id") or oi.subscription_id
        self._notify(oi, res.get("subscribers", []))
        return ref

    def _ovn_of(self, ref: dict) -> str | None:
        """OVN của ý định USS khác. DSS chỉ trả OVN cho chủ ý định (người khác thấy "Available from USS"), nên hỏi thẳng USS
        quản lý ý định đó. Không hỏi được thì bỏ qua: DSS sẽ từ chối (409) và lần đồng bộ sau thử lại."""
        ovn = ref.get("ovn")
        if ovn and ovn != OVN_HIDDEN:
            return ovn
        base = ref.get("uss_base_url")
        if not base:
            return None
        try:
            return self.dss.uss_get(base, f"/uss/v1/operational_intents/{ref['id']}")["operational_intent"]["reference"]["ovn"]
        except Exception as e:  # noqa: BLE001
            log.warning("lấy OVN ý định %s từ %s: %s", ref.get("id"), base, e)
            return None

    def _notify(self, oi: OperationalIntent, subscribers: list[dict], deleted: bool = False) -> None:
        """Gửi chi tiết ý định (hoặc báo đã xoá) cho mọi USS đã đăng ký vùng, trừ chính B1."""
        for sub in subscribers:
            base = sub.get("uss_base_url")
            if not base or base.rstrip("/") == self.s.uss_base_url.rstrip("/"):
                continue
            body = {"operational_intent_id": str(oi.id), "subscriptions": sub.get("subscriptions", [])}
            if not deleted:
                body["operational_intent"] = self.details(oi)
            try:
                self.dss.uss_post(base, "/uss/v1/operational_intents", body)
            except Exception as e:  # noqa: BLE001  USS khác không nhận thông báo không làm hỏng ý định của B1
                log.warning("thông báo %s tới %s: %s", oi.id, base, e)

    def details(self, oi: OperationalIntent) -> dict:
        """OperationalIntent (reference + details) theo utm.yaml, cho USS khác đọc hoặc nhận thông báo."""
        return {"reference": {"id": str(oi.id), "manager": self.s.uss_client_id, "uss_availability": "Normal",
                              "version": oi.version, "state": oi.dss_state or oi.state, "ovn": oi.ovn,
                              "time_start": min((v["time_start"] for v in oi.volumes), key=lambda t: t["value"]),
                              "time_end": max((v["time_end"] for v in oi.volumes), key=lambda t: t["value"]),
                              "uss_base_url": self.s.uss_base_url, "subscription_id": oi.subscription_id or ""},
                "details": {"volumes": oi.volumes, "off_nominal_volumes": [], "priority": oi.priority}}

    # ---------- vòng đồng bộ ----------

    def tick(self) -> None:
        import time
        if not self.s.uss_enabled:
            return
        if time.monotonic() - self._last_tick < self.s.uss_sync_s:
            return
        self._last_tick = time.monotonic()
        try:
            self.sync()
        except Exception as e:  # noqa: BLE001
            log.warning("đồng bộ ý định bay: %s", e)

    def sync(self, now: dt.datetime | None = None) -> dict:
        now = now or dt.datetime.now(dt.timezone.utc)
        horizon = now + dt.timedelta(hours=self.s.uss_horizon_h)
        flights = {f["id"]: f for f in self.operations.in_states(ACTIVE_FLIGHT_STATES)
                   if f["starts_at"] and f["ends_at"] and f["block_ids"] and f["ends_at"] > now and f["starts_at"] < horizon}
        done = {"created": 0, "updated": 0, "ended": 0, "errors": 0}
        with self.lock, self.sm() as s:
            live = {o.flight_id: o for o in s.scalars(select(OperationalIntent).where(OperationalIntent.ended_at.is_(None)))}
            for fid, f in flights.items():
                oi = live.get(fid)
                want = WANT[f["state"]]
                try:
                    vols = self.volumes(f)
                    if oi is None:
                        oi = OperationalIntent(id=uuid.uuid4(), flight_id=fid, state=want, volumes=vols, priority=self.s.uss_priority)
                        s.add(oi)
                        self._put(oi, want, vols)
                        done["created"] += 1
                        self.audit.record(SYSTEM, "uss.operational_intent.create", target_type="flight", target_id=fid,
                                          detail={"id": str(oi.id), "state": oi.dss_state, "ovn": oi.ovn})
                    elif oi.dss_state != want or oi.volumes != vols:
                        self._put(oi, want, vols)
                        done["updated"] += 1
                        self.audit.record(SYSTEM, "uss.operational_intent.update", target_type="flight", target_id=fid,
                                          detail={"id": str(oi.id), "state": oi.dss_state, "ovn": oi.ovn})
                    oi.last_error, oi.attempts, oi.synced_at = None, 0, now
                except (DssError, ValueError, OSError) as e:
                    done["errors"] += 1
                    if oi is not None:
                        oi.last_error, oi.attempts = str(e)[:1000], (oi.attempts or 0) + 1
                    log.warning("ý định bay của chuyến %s: %s", fid, e)
                s.commit()
            for fid, oi in live.items():
                if fid in flights:
                    continue
                try:
                    if oi.ovn:
                        res = self.dss.delete_oir(str(oi.id), oi.ovn)
                        self._notify(oi, res.get("subscribers", []), deleted=True)
                    oi.state, oi.dss_state, oi.ended_at, oi.last_error = "Ended", "Ended", now, None
                    done["ended"] += 1
                    self.audit.record(SYSTEM, "uss.operational_intent.end", target_type="flight", target_id=fid,
                                      detail={"id": str(oi.id)})
                except DssError as e:
                    if e.status == 404:  # DSS không còn: coi như đã kết thúc
                        oi.state, oi.dss_state, oi.ended_at = "Ended", "Ended", now
                    else:
                        done["errors"] += 1
                        oi.last_error, oi.attempts = str(e)[:1000], (oi.attempts or 0) + 1
                s.commit()
        return done

    # ---------- đọc ----------

    def for_flight(self, flight_id: uuid.UUID) -> list[dict]:
        with self.sm() as s:
            rows = s.scalars(select(OperationalIntent).where(OperationalIntent.flight_id == flight_id)
                             .order_by(OperationalIntent.created_at)).all()
            return [{"id": str(o.id), "state": o.state, "dss_state": o.dss_state, "ovn": o.ovn, "version": o.version,
                     "priority": o.priority, "volumes": o.volumes, "subscription_id": o.subscription_id, "last_error": o.last_error,
                     "synced_at": o.synced_at, "ended_at": o.ended_at} for o in rows]

    def get(self, entity_id: uuid.UUID) -> OperationalIntent | None:
        with self.sm() as s:
            return s.get(OperationalIntent, entity_id)
