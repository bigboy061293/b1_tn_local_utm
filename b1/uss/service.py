"""Ý định bay F3548 cho các chuyến B1: dựng, kiểm xung đột, gửi DSS, đổi trạng thái, kết thúc; trả lời USS khác.

Vòng đồng bộ (`tick`, gọi theo vòng kiểm định kỳ) so chuyến bay của B1 với ý định bay đã gửi, rồi gửi phần chênh lệch. Nhờ vậy
lớp quy tắc (xếp lịch, cho phép cất cánh, thang dừng) không phải gọi DSS, và DSS tạm mất thì lần sau gửi lại.

| Chuyến B1 | Ý định bay |
|---|---|
| scheduled, suspended | Accepted |
| cleared, airborne | Activated |
| airborne, giám sát báo lệch khỏi vùng bình thường | Nonconforming |
| airborne, ra khỏi khối hoặc rào địa lý, hay mất C2 | Contingent |
| landed, closed, cancelled, hoặc đã quá giờ kết thúc | xoá khỏi DSS (Ended) |

- **Không gian:** mỗi khối của chuyến là một Volume4D: đa giác khối co vào trong `B1_USS_INSET_M` (bước 1: hai khối liền nhau
  chung cạnh), tầng khai thác đổi sang WGS84 bằng hằng số địa hình và geoid tạm (`B1_TERRAIN_ELEV_M`, `B1_GEOID_UNDULATION_M`).
  Khi Nonconforming hoặc Contingent thêm một vùng ngoài kế hoạch quanh vị trí tàu bay (`B1_USS_OFF_NOMINAL_RADIUS_M`).
- **Thời gian:** khung giờ đã xếp của chuyến.
- **Khoá (`key`):** OVN của mọi ý định khác trong vùng, lấy ngay trước khi gửi, để DSS nhận là B1 đã biết các ý định đó.
- **Xung đột chiến lược:** ý định mới hoặc đổi vùng không được giao với ý định Accepted/Activated/Nonconforming/Contingent của
  USS khác có độ ưu tiên bằng hoặc cao hơn. Có xung đột thì không gửi, phát cảnh báo `USS_CONFLICT` cho chuyến.
- **Đăng ký:** DSS tạo đăng ký ngầm cho mỗi ý định (`new_subscription`); USS khác thay đổi ý định trong vùng thì DSS báo B1.
- **Thông báo:** DSS trả danh sách USS đã đăng ký vùng; B1 gửi chi tiết ý định cho từng USS (`POST /uss/v1/operational_intents`).
"""
from __future__ import annotations

import datetime as dt
import logging
from collections import deque
import threading
import time
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from b1 import geo
from b1.audit.service import SYSTEM
from b1.monitoring import rules
from b1.uss import geom
from b1.uss.dss import DssClient, DssError
from b1.uss.models import ForeignIntent, OperationalIntent

log = logging.getLogger(__name__)

WANT = {"scheduled": "Accepted", "suspended": "Accepted", "cleared": "Activated", "airborne": "Activated"}
ACTIVE_FLIGHT_STATES = tuple(WANT)
OVN_HIDDEN = "Available from USS"
BLOCKING_STATES = ("Accepted", "Activated", "Nonconforming", "Contingent")
OFF_NOMINAL = ("Nonconforming", "Contingent")
CONTINGENT_ALERTS = ("BOUNDARY", "C2_LINK")
CONFLICT_PREFIX = "xung đột chiến lược"
DOWN_LOW, DOWN_HIGH = -(10 ** 9), 10 ** 9   # ưu tiên gán cho ý định của USS đang Down (SCD0005)


class UssConflict(ValueError):
    def __init__(self, others: list[dict]):
        super().__init__(CONFLICT_PREFIX + " với " + ", ".join(
            f"{o['id']} ({o.get('manager') or o.get('uss_base_url')}, ưu tiên {o['priority']}, {o['state']})" for o in others))
        self.others = others


class UssUnverifiable(ValueError):
    """Không lấy được chi tiết hợp lệ của một ý định khác trong vùng, nên không chứng minh được là không xung đột (SCD0035)."""


OI_STATES = ("Accepted", "Activated", "Nonconforming", "Contingent")


def _bad_volume(v) -> str | None:
    if not isinstance(v, dict) or not isinstance(v.get("volume"), dict):
        return "volume không phải đối tượng"
    vol = v["volume"]
    poly, circ = vol.get("outline_polygon"), vol.get("outline_circle")
    if bool(poly) == bool(circ):
        return "volume phải có đúng một đường bao"
    if poly and not (isinstance(poly.get("vertices"), list) and len(poly["vertices"]) >= 3 and all(
            isinstance(p, dict) and _num(p.get("lat")) and _num(p.get("lng")) for p in poly["vertices"])):
        return "outline_polygon không hợp lệ"
    if circ and not (isinstance(circ.get("center"), dict) and _num(circ["center"].get("lat")) and _num(circ["center"].get("lng"))
                     and isinstance(circ.get("radius"), dict) and _num(circ["radius"].get("value"))):
        return "outline_circle không hợp lệ"
    for k in ("altitude_lower", "altitude_upper"):
        a = vol.get(k)
        if a is not None and not (isinstance(a, dict) and _num(a.get("value")) and a.get("reference") == "W84"):
            return f"{k} không hợp lệ"
    for k in ("time_start", "time_end"):
        t = v.get(k)
        if t is not None:
            try:
                dt.datetime.fromisoformat(str(t["value"]).replace("Z", "+00:00"))
            except (KeyError, TypeError, ValueError):
                return f"{k} không hợp lệ"
    return None


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def invalid_operational_intent(oi, entity_id: str | None = None) -> str | None:
    """Kiểm OperationalIntent (utm.yaml) USS khác gửi tới. Trả lý do nếu không hợp lệ."""
    if not isinstance(oi, dict) or not isinstance(oi.get("reference"), dict) or not isinstance(oi.get("details"), dict):
        return "thiếu reference hoặc details"
    r, d = oi["reference"], oi["details"]
    for k in ("id", "manager", "ovn", "uss_base_url"):
        if not isinstance(r.get(k), str) or not r[k]:
            return f"reference.{k} không hợp lệ"
    if entity_id is not None and r["id"] != entity_id:
        return "reference.id khác ý định được hỏi"
    if r.get("state") not in OI_STATES:
        return f"reference.state không hợp lệ: {r.get('state')!r}"
    if not isinstance(r.get("version"), int) or isinstance(r.get("version"), bool):
        return "reference.version không phải số nguyên"
    p = d.get("priority", 0)
    if not isinstance(p, int) or isinstance(p, bool):
        return f"details.priority không phải số nguyên: {p!r}"
    vols, offn = d.get("volumes", []), d.get("off_nominal_volumes", [])
    if not isinstance(vols, list) or not isinstance(offn, list):
        return "details.volumes không phải danh sách"
    for v in vols + offn:
        bad = _bad_volume(v)
        if bad:
            return "details: " + bad
    return None


def _t(x: dt.datetime) -> dict:
    return {"value": x.astimezone(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"), "format": "RFC3339"}


class UssService:
    def __init__(self, sm: sessionmaker[Session], settings, *, operations, airspace, audit, monitor=None,
                 dss: DssClient | None = None):
        self.sm, self.s, self.operations, self.airspace, self.audit, self.monitor = sm, settings, operations, airspace, audit, monitor
        self.dss = dss or DssClient(settings)
        self.lock = threading.Lock()
        self._last_tick = 0.0
        # Thông báo xung đột cho người dùng (SCD0090, SCD0095)
        self.user_notifications: deque[dict] = deque(maxlen=1000)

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
            # Khối hành lang liền nhau chung cạnh nên co vào trong; vùng bay khu vực đứng riêng, có thể lõm: giữ nguyên ranh khai.
            pts = geo.open_ring(ring) if b.get("kind") == "area" else geo.inset_ring(ring, self.s.uss_inset_m)
            out.append({"volume": {"outline_polygon": {"vertices": [{"lat": round(la, 7), "lng": round(lo, 7)} for lo, la in pts]},
                                   "altitude_lower": {"value": round(self.to_w84(b["floor_m"], b["floor_ref"]), 1), "reference": "W84",
                                                      "units": "M"},
                                   "altitude_upper": {"value": round(self.to_w84(b["ceiling_m"], b["ceiling_ref"]), 1),
                                                      "reference": "W84", "units": "M"}},
                        "time_start": _t(flight["starts_at"]), "time_end": _t(flight["ends_at"])})
        return out

    def desired_state(self, flight: dict) -> str:
        """Trạng thái ý định theo chuyến; chuyến đang bay xét thêm cảnh báo giám sát (Contingent trước Nonconforming)."""
        want = WANT[flight["state"]]
        if flight["state"] != "airborne" or self.monitor is None:
            return want
        fid = flight["id"]
        if any(self.monitor.is_open(fid, k) for k in CONTINGENT_ALERTS):
            return "Contingent"
        live = self.monitor.live.get(fid) or {}
        return "Nonconforming" if live.get("conformance") == "nonconforming" else want

    def off_nominal(self, flight: dict, current: list[dict], vols: list[dict], now: dt.datetime) -> list[dict]:
        """Vùng ngoài kế hoạch: hình tròn quanh vị trí tàu bay, từ sàn đến trần của các khối, tới hết khung giờ của chuyến.
        Giữ vùng cũ khi tàu bay còn cách tâm dưới nửa bán kính, để không gửi DSS mỗi giây."""
        live = (self.monitor.live.get(flight["id"]) if self.monitor else None) or {}
        if "lat" not in live:
            return current
        if current:
            c = current[0]["volume"]["outline_circle"]["center"]
            if geo.distance_m((live["lon"], live["lat"]), (c["lng"], c["lat"])) < self.s.uss_off_nominal_radius_m / 2:
                return current
        lo = min(v["volume"]["altitude_lower"]["value"] for v in vols)
        hi = max(v["volume"]["altitude_upper"]["value"] for v in vols)
        return [{"volume": {"outline_circle": {"center": {"lat": round(live["lat"], 7), "lng": round(live["lon"], 7)},
                                               "radius": {"value": self.s.uss_off_nominal_radius_m, "units": "M"}},
                            "altitude_lower": {"value": lo, "reference": "W84", "units": "M"},
                            "altitude_upper": {"value": hi, "reference": "W84", "units": "M"}},
                 "time_start": _t(now), "time_end": _t(max(flight["ends_at"], now + dt.timedelta(minutes=5)))}]

    @staticmethod
    def bounding(volumes: list[dict]) -> dict:
        """Một Volume4D bao mọi volume (để hỏi DSS các ý định trong vùng)."""
        lats, lngs = [], []
        for x in volumes:
            v = x["volume"]
            if v.get("outline_polygon"):
                lats += [p["lat"] for p in v["outline_polygon"]["vertices"]]
                lngs += [p["lng"] for p in v["outline_polygon"]["vertices"]]
            else:
                c, r = v["outline_circle"]["center"], v["outline_circle"]["radius"]["value"]
                kx, ky = geo.scale(c["lat"])
                lats += [c["lat"] - r / ky, c["lat"] + r / ky]
                lngs += [c["lng"] - r / kx, c["lng"] + r / kx]
        lo = min(x["volume"]["altitude_lower"]["value"] for x in volumes)
        hi = max(x["volume"]["altitude_upper"]["value"] for x in volumes)
        return {"volume": {"outline_polygon": {"vertices": [
                    {"lat": min(lats), "lng": min(lngs)}, {"lat": min(lats), "lng": max(lngs)},
                    {"lat": max(lats), "lng": max(lngs)}, {"lat": max(lats), "lng": min(lngs)}]},
                    "altitude_lower": {"value": lo, "reference": "W84", "units": "M"},
                    "altitude_upper": {"value": hi, "reference": "W84", "units": "M"}},
                "time_start": min((x["time_start"] for x in volumes), key=lambda t: t["value"]),
                "time_end": max((x["time_end"] for x in volumes), key=lambda t: t["value"])}

    # ---------- ý định của USS khác ----------

    def _foreign(self, s: Session, ref: dict) -> dict | None:
        """Chi tiết ý định USS khác: dùng bản đã lưu nếu cùng phiên bản, không thì hỏi USS quản lý. Trả None khi không hỏi được."""
        row = s.get(ForeignIntent, ref["id"])
        ver = int(ref.get("version") or 0)
        if row is not None and row.deleted_at is None and row.ovn and ver and row.version == ver:
            return _foreign_out(row)
        base = ref.get("uss_base_url")
        if not base:
            return None
        if base.rstrip("/") == self.s.uss_base_url.rstrip("/"):  # ý định khác của chính B1: đọc tại chỗ
            try:
                mine = s.get(OperationalIntent, uuid.UUID(ref["id"]))
            except ValueError:
                mine = None
            if mine is None or not mine.ovn:
                return None
            d = self.details(mine)
            return {"id": ref["id"], "manager": self.s.uss_client_id, "uss_base_url": base, "ovn": mine.ovn, "version": mine.version,
                    "state": mine.dss_state, "priority": mine.priority, "volumes": d["details"]["volumes"],
                    "off_nominal_volumes": d["details"]["off_nominal_volumes"]}
        try:
            oi = self.dss.uss_get(base, f"/uss/v1/operational_intents/{ref['id']}")["operational_intent"]
        except Exception as e:  # noqa: BLE001  USS khác không trả lời: không kiểm được xung đột, lần sau thử lại
            log.warning("lấy ý định %s từ %s: %s", ref.get("id"), base, e)
            return None
        bad = invalid_operational_intent(oi, ref["id"])
        if bad:
            log.warning("ý định %s từ %s không hợp lệ: %s", ref.get("id"), base, bad)
            return None
        return _foreign_out(self._store_foreign(s, oi, "fetch"))

    @staticmethod
    def _store_foreign(s: Session, oi: dict, source: str) -> ForeignIntent:
        r, d = oi["reference"], oi.get("details") or {}
        row = s.get(ForeignIntent, r["id"]) or ForeignIntent(id=r["id"])
        row.manager, row.uss_base_url, row.ovn = r.get("manager"), r.get("uss_base_url"), r.get("ovn")
        row.version, row.state, row.priority = int(r.get("version") or 0), r.get("state"), int(d.get("priority") or 0)
        row.volumes, row.off_nominal_volumes = d.get("volumes") or [], d.get("off_nominal_volumes") or []
        row.source, row.deleted_at = source, None
        s.add(row)
        return row

    def on_notification(self, body: dict) -> None:
        """USS khác báo ý định của họ đổi hoặc bị xoá (PutOperationalIntentDetailsParameters)."""
        with self.sm() as s:
            oi = body.get("operational_intent")
            if oi:
                bad = invalid_operational_intent(oi, body["operational_intent_id"])
                if bad:
                    raise ValueError(bad)
                row = self._store_foreign(s, oi, "notify")
                self._conflicts_created_by(s, _foreign_out(row))
            else:
                row = s.get(ForeignIntent, body["operational_intent_id"])
                if row is not None:
                    row.deleted_at = dt.datetime.now(dt.timezone.utc)
            s.commit()

    def notify_user(self, flight_id: uuid.UUID, kind: str, n: int, text: str) -> None:
        self.user_notifications.append({"observed_at": dt.datetime.now(dt.timezone.utc), "flight_id": str(flight_id),
                                        "kind": kind, "conflicts": "Single" if n == 1 else "Multiple", "text": text})

    def _conflicts_created_by(self, s: Session, other: dict) -> None:
        """SCD0095: ý định USS khác vừa đổi giao với ý định đang có hiệu lực của B1: báo người dùng (chuyến B1: cảnh báo)."""
        if other["state"] not in BLOCKING_STATES:
            return
        theirs = other["volumes"] + other["off_nominal_volumes"]
        for oi in s.scalars(select(OperationalIntent).where(OperationalIntent.ended_at.is_(None), OperationalIntent.ovn.is_not(None))):
            if not geom.any_intersect((oi.volumes or []) + (oi.off_nominal_volumes or []), theirs):
                continue
            text = f"ý định {other['id']} của {other.get('manager')} (ưu tiên {other['priority']}, {other['state']}) giao với ý định {oi.id}"
            self.notify_user(oi.flight_id, "conflict_by_other", 1, text)
            if oi.kind == "b1" and self.monitor is not None:
                self.monitor.raise_condition(rules.Condition("USS_CONFLICT_BY_OTHER", "warning", "USS khác tạo xung đột với chuyến: " + text,
                                                             subject=other["id"], data={"other": other["id"]}), oi.flight_id)

    def conflicts(self, volumes: list[dict], others: list[dict], priority: int | None = None,
                  old_volumes: list[dict] | None = None, flying: bool = False) -> list[dict]:
        """Ý định USS khác chặn `volumes`: đang có hiệu lực, ưu tiên bằng hoặc cao hơn, giao 4 chiều. Khi sửa hoặc kích hoạt
        ý định đã có (`old_volumes`), xung đột **cùng ưu tiên** đã có từ trước với vùng cũ không tính (chỉ không được tạo xung đột
        mới); xung đột với ưu tiên **cao hơn** chặn (F3548 SCD0020, SCD0025), trừ khi đang bay sửa tiếp (`flying`, SCD0030)."""
        mine = self.s.uss_priority if priority is None else priority
        out = []
        for o in others:
            theirs = o["volumes"] + o["off_nominal_volumes"]
            if o["state"] not in BLOCKING_STATES or o["priority"] < mine or not geom.any_intersect(volumes, theirs):
                continue
            if old_volumes and (o["priority"] == mine or flying) and geom.any_intersect(old_volumes, theirs):
                continue
            out.append(o)
        return out

    def _orphan(self, s: Session, ref: dict) -> bool:
        """Ý định mang địa chỉ của chính B1 nhưng CSDL của B1 không biết hoặc đã kết thúc (ví dụ sau khi khôi phục CSDL từ bản
        sao lưu cũ, hoặc lần xoá trước không tới DSS): B1 là chủ nên DSS cho thấy OVN; xoá khỏi DSS để không tự chặn mình."""
        if (ref.get("uss_base_url") or "").rstrip("/") != self.s.uss_base_url.rstrip("/"):
            return False
        try:
            mine = s.get(OperationalIntent, uuid.UUID(ref["id"]))
        except ValueError:
            return False
        if mine is not None and mine.ended_at is None:
            return False
        try:
            self.dss.delete_oir(ref["id"], ref["ovn"])
        except DssError as e:
            if e.status != 404:
                log.warning("xoá ý định mồ côi %s: %s", ref["id"], e)
                return False
        log.warning("đã xoá ý định mồ côi %s của B1 khỏi DSS", ref["id"])
        self.audit.record(SYSTEM, "uss.operational_intent.orphan_removed", target_type="operational_intent", target_id=ref["id"],
                          detail={"state": ref.get("state")})
        return True

    def survey(self, s: Session, own_id: str, extents: list[dict], need_details: bool) -> tuple[list[str], list[dict]]:
        """Hỏi DSS các ý định khác trong vùng: trả (khoá OVN, chi tiết các ý định lấy được)."""
        refs = [x for x in self.dss.query_oirs(self.bounding(extents)) if x["id"] != own_id]
        key, details = [], []
        for x in refs:
            visible = x.get("ovn") and x["ovn"] != OVN_HIDDEN
            if visible and self._orphan(s, x):
                continue
            if visible:
                key.append(x["ovn"])
            if need_details or not visible:
                f = self._foreign(s, x)
                if f is None and x.get("uss_availability") == "Down":
                    # SCD0005: USS quản lý bị đánh dấu Down và không trả lời: ý định Accepted coi như ưu tiên thấp hơn mọi mức,
                    # ý định đang bay coi như ưu tiên cao nhất, chiếm cả vùng đang xét. Không đưa OVN vào khoá.
                    if visible:
                        key.remove(x["ovn"])
                    area = [self.bounding(extents)]
                    accepted = x.get("state") == "Accepted"
                    details.append({"id": x["id"], "manager": x.get("manager"), "uss_base_url": x.get("uss_base_url"), "ovn": None,
                                    "version": int(x.get("version") or 0), "state": x.get("state"),
                                    "priority": DOWN_LOW if accepted else DOWN_HIGH,
                                    "volumes": area if x.get("state") in ("Accepted", "Activated") else [],
                                    "off_nominal_volumes": area if x.get("state") in OFF_NOMINAL else []})
                    continue
                if f is None:
                    raise UssUnverifiable(f"không lấy được chi tiết hợp lệ của ý định {x['id']} "
                                          f"từ {x.get('uss_base_url')}: không kiểm được xung đột")
                details.append(f)
                if f["ovn"] and f["ovn"] not in key:
                    key.append(f["ovn"])
        return key, details

    # ---------- gửi DSS ----------

    def _put(self, s: Session, oi: OperationalIntent, state: str, volumes: list[dict], off_nominal: list[dict],
             check: bool, old_volumes: list[dict] | None = None) -> dict:
        extents = volumes + off_nominal
        key, details = self.survey(s, str(oi.id), extents, check)
        if check and state not in OFF_NOMINAL:
            # Ý định đang bay (Activated) được sửa dù còn xung đột có từ trước với ưu tiên cao hơn (SCD0030), để giảm xung đột
            hit = self.conflicts(volumes, details, oi.priority, old_volumes,
                                 flying=oi.dss_state == "Activated" and state == "Activated")
            if hit:
                raise UssConflict(hit)
        # SCD0090: ý định được đi tiếp dù vẫn giao với ý định khác (ưu tiên thấp hơn, xung đột có từ trước): báo người dùng
        allowed = [o for o in details if o["state"] in BLOCKING_STATES and geom.any_intersect(extents, o["volumes"] + o["off_nominal_volumes"])]
        params = {"extents": extents, "key": key, "state": state, "uss_base_url": self.s.uss_base_url}
        if oi.subscription_id:
            params["subscription_id"] = oi.subscription_id
        else:
            params["new_subscription"] = {"uss_base_url": self.s.uss_base_url, "notify_for_constraints": False}
        res = self.dss.put_oir(str(oi.id), params, oi.ovn, cmsa=state in OFF_NOMINAL or oi.dss_state in OFF_NOMINAL)
        ref = res["operational_intent_reference"]
        oi.ovn, oi.version, oi.dss_state, oi.state = ref["ovn"], int(ref.get("version", 0)), ref["state"], state
        oi.volumes, oi.off_nominal_volumes = volumes, off_nominal
        oi.subscription_id = ref.get("subscription_id") or oi.subscription_id
        oi.uss_availability = ref.get("uss_availability") or "Unknown"
        if allowed:
            self.notify_user(oi.flight_id, "conflict_by_self", len(allowed),
                             f"ý định {oi.id} ({state}) giao với " + ", ".join(o["id"] for o in allowed))
        self._notify(oi, res.get("subscribers", []))
        return ref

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
        allv = (oi.volumes or []) + (oi.off_nominal_volumes or [])
        return {"reference": {"id": str(oi.id), "manager": self.s.uss_client_id, "uss_availability": oi.uss_availability or "Unknown",
                              "version": oi.version, "state": oi.dss_state or oi.state, "ovn": oi.ovn,
                              "time_start": min((v["time_start"] for v in allv), key=lambda t: t["value"]),
                              "time_end": max((v["time_end"] for v in allv), key=lambda t: t["value"]),
                              "uss_base_url": self.s.uss_base_url, "subscription_id": oi.subscription_id or ""},
                "details": {"volumes": oi.volumes, "off_nominal_volumes": oi.off_nominal_volumes or [], "priority": oi.priority}}

    # ---------- vòng đồng bộ ----------

    def tick(self) -> None:
        if not self.s.uss_enabled:
            return
        if time.monotonic() - self._last_tick < self.s.uss_sync_s:
            return
        self._last_tick = time.monotonic()
        try:
            self.sync()
        except Exception as e:  # noqa: BLE001
            log.warning("đồng bộ ý định bay: %s", e)

    def _alert(self, fid: uuid.UUID, conflict: UssConflict | None) -> None:
        if self.monitor is None:
            return
        if conflict is None:
            self.monitor.resolve_condition(fid, "USS_CONFLICT", None)
            return
        others = [{k: o[k] for k in ("id", "manager", "priority", "state")} for o in conflict.others]
        self.monitor.raise_condition(rules.Condition("USS_CONFLICT", "warning", "Ý định bay xung đột với USS khác, chưa gửi DSS",
                                                     data={"others": others}), fid)

    def sync(self, now: dt.datetime | None = None) -> dict:
        now = now or dt.datetime.now(dt.timezone.utc)
        horizon = now + dt.timedelta(hours=self.s.uss_horizon_h)
        flights = {f["id"]: f for f in self.operations.in_states(ACTIVE_FLIGHT_STATES)
                   if f["starts_at"] and f["ends_at"] and f["block_ids"] and f["ends_at"] > now and f["starts_at"] < horizon}
        done = {"created": 0, "updated": 0, "ended": 0, "errors": 0, "conflicts": 0}
        with self.lock, self.sm() as s:
            live = {o.flight_id: o for o in s.scalars(select(OperationalIntent).where(OperationalIntent.ended_at.is_(None),
                                                                                      OperationalIntent.kind == "b1"))}
            for fid, f in flights.items():
                oi = live.get(fid)
                try:
                    want = self.desired_state(f)
                    vols = self.volumes(f)
                    cur = (oi.off_nominal_volumes or []) if oi else []
                    offn = self.off_nominal(f, cur, vols, now) if want in OFF_NOMINAL else []
                    if oi is None:
                        oi = OperationalIntent(id=uuid.uuid4(), flight_id=fid, state=want, volumes=vols, priority=self.s.uss_priority)
                        s.add(oi)
                    new = oi.ovn is None
                    if new or oi.dss_state != want or oi.volumes != vols or cur != offn:
                        self._put(s, oi, want, vols, offn, check=True, old_volumes=None if new else oi.volumes)
                        done["created" if new else "updated"] += 1
                        self.audit.record(SYSTEM, "uss.operational_intent." + ("create" if new else "update"), target_type="flight",
                                          target_id=fid, detail={"id": str(oi.id), "state": oi.dss_state, "ovn": oi.ovn})
                        if (oi.last_error or "").startswith(CONFLICT_PREFIX):
                            self._alert(fid, None)
                    oi.last_error, oi.attempts, oi.synced_at = None, 0, now
                except UssConflict as e:
                    done["conflicts"] += 1
                    first = not (oi.last_error or "").startswith(CONFLICT_PREFIX)
                    oi.last_error, oi.attempts = str(e)[:1000], (oi.attempts or 0) + 1
                    if first:
                        self.audit.record(SYSTEM, "uss.operational_intent.conflict", "rejected", target_type="flight", target_id=fid,
                                          detail={"id": str(oi.id), "others": [o["id"] for o in e.others]})
                        self._alert(fid, e)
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
                    self._alert(fid, None)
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
                     "priority": o.priority, "volumes": o.volumes, "off_nominal_volumes": o.off_nominal_volumes or [],
                     "subscription_id": o.subscription_id, "last_error": o.last_error, "synced_at": o.synced_at,
                     "ended_at": o.ended_at} for o in rows]

    def get(self, entity_id: uuid.UUID) -> OperationalIntent | None:
        with self.sm() as s:
            return s.get(OperationalIntent, entity_id)

    def ready_for_takeoff(self, flight_id: uuid.UUID) -> tuple[bool, str]:
        """Điều kiện cho phép cất cánh khi bật USS: DSS đã nhận ý định bay của chuyến (F3548 không cho kích hoạt khi chưa có)."""
        with self.sm() as s:
            oi = s.scalar(select(OperationalIntent).where(OperationalIntent.flight_id == flight_id, OperationalIntent.ended_at.is_(None))
                          .order_by(OperationalIntent.created_at.desc()).limit(1))
            if oi is None or not oi.ovn:
                why = oi.last_error if oi is not None and oi.last_error else "chưa gửi được lên DSS"
                return False, f"ý định bay chưa được DSS nhận: {why}"[:500]
            if (oi.last_error or "").startswith(CONFLICT_PREFIX):
                return False, oi.last_error[:500]
            return True, f"ý định bay {oi.id} đã có ở DSS ({oi.dss_state})"

    def published(self, entity_id: uuid.UUID) -> dict | None:
        """Chi tiết ý định B1 đang có ở DSS (cho USS khác hỏi); None nếu không có hoặc đã kết thúc."""
        with self.sm() as s:
            oi = s.get(OperationalIntent, entity_id)
            if oi is None or oi.ended_at is not None or not oi.ovn:
                return None
            return self.details(oi)

    def telemetry(self, entity_id: uuid.UUID) -> tuple[str, dict | None]:
        """Vị trí mới nhất khi ý định đang Nonconforming/Contingent. Trả ("missing" | "nominal" | "none" | "ok", body)."""
        with self.sm() as s:
            oi = s.get(OperationalIntent, entity_id)
            if oi is None or oi.ended_at is not None:
                return "missing", None
            if oi.dss_state not in OFF_NOMINAL:
                return "nominal", None
            fid = oi.flight_id
        live = (self.monitor.live.get(fid) if self.monitor else None) or {}
        if "lat" not in live:
            return "none", None
        pos = {"latitude": live["lat"], "longitude": live["lon"], "extrapolated": False}
        if live.get("alt_amsl") is not None:
            pos["altitude"] = {"value": round(live["alt_amsl"] + self.s.geoid_undulation_m, 1), "reference": "W84", "units": "M"}
        tel = {"time_measured": {"value": str(live["t_source"]).replace("+00:00", "Z"), "format": "RFC3339"}, "position": pos}
        if live.get("ground_speed") is not None:
            tel["velocity"] = {"speed": live["ground_speed"], "units_speed": "MetersPerSecond", "track": live.get("track") or 0}
        nxt = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=1)
        return "ok", {"operational_intent_id": str(entity_id), "telemetry": tel, "next_telemetry_opportunity": _t(nxt)}


def _foreign_out(row: ForeignIntent) -> dict:
    return {"id": row.id, "manager": row.manager, "uss_base_url": row.uss_base_url, "ovn": row.ovn, "version": row.version,
            "state": row.state, "priority": row.priority, "volumes": row.volumes or [],
            "off_nominal_volumes": row.off_nominal_volumes or []}
