"""Network Remote ID theo ASTM F3411-22a: B1 là bên cung cấp Remote ID (Service Provider) cho mọi chuyến trong hành lang.

Nguồn dữ liệu là telemetry I-07 của chuyến (qua `MonitorService.on_sample`). B1 làm ba việc của bên cung cấp:

- **ISA**: khi chuyến được cho phép cất cánh hoặc đang bay, B1 đăng ký lên DSS một vùng dịch vụ nhận dạng cho mỗi khối hành
  lang chuyến dùng (đa giác khối, trần và sàn khối theo W84), thời hạn tới giờ kết thúc dự kiến và kéo dài khi chuyến bay quá
  giờ. Sau khi chuyến hạ cánh, ISA còn giữ tới khi điểm cuối cũ hơn 60 giây rồi mới xoá (NET0610). Mỗi lần tạo, sửa, xoá ISA,
  B1 báo cho bên hiển thị đã đăng ký theo dõi vùng đó (NET0730).
- **Trả dữ liệu cho bên hiển thị** (`GET /rid/v2/uss/flights`, `/flights/{id}/details`): chỉ trả điểm trong 60 giây gần
  nhất (NetMaxNearRealTimeDataPeriodSeconds), từ chối khung nhìn có đường chéo quá 7 km (413). Khi mất telemetry, B1 vẫn trả
  điểm cuối cùng kèm nhãn thời gian của nó trong 60 giây, để bên hiển thị thấy chuyến mất kết nối (NET0320).
- **Báo người điều khiển** khi tốc độ cập nhật dưới 1 Hz (NET0040): mở cảnh báo `RID_SLOW` của giám sát và ghi thông báo.

Chuyến thử của giao diện kiểm thử InterUSS (`/rid/injection`) đi qua đúng các đường mã trên: telemetry nạp sẵn được "phát"
dần theo nhãn thời gian, ISA đăng ký bằng cùng hàm, dữ liệu trả bằng cùng hàm chọn điểm.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import math
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from b1 import geo
from b1.audit.service import SYSTEM
from b1.monitoring import rules
from b1.rid.models import ServiceArea
from b1.uss.dss import SCOPE_RID_SP, DssError

log = logging.getLogger(__name__)

NEAR_RT_S = 60.0          # NetMaxNearRealTimeDataPeriodSeconds
MAX_DIAGONAL_KM = 7.0     # NetMaxDisplayAreaDiagonalKm
ISA_TAIL_S = 60.2         # ISA còn ít nhất 60 giây sau điểm cuối (NET0610)
TRACK_KEEP_S = 300.0      # giữ vết chuyến B1 trong bộ nhớ 5 phút sau điểm cuối (tra chi tiết)
ORPHAN_SCAN_S = 300.0     # quét ISA mồ côi của B1 ở DSS mỗi 5 phút
ISA_STATES = ("cleared", "airborne")
RID_NS = uuid.UUID("6f1d0c1e-8a5b-4b8e-9a37-2f1b6d1e7a01")   # mã chuyến công bố = uuid5(RID_NS, mã chuyến B1)
TEST_ALT = (0.0, 3048.0)  # ISA của chuyến thử: như mock_uss của InterUSS
MANDATORY_STATE = ("timestamp", "timestamp_accuracy", "position", "track", "speed", "speed_accuracy", "vertical_speed")
MANDATORY_POSITION = ("lat", "lng", "alt")
RATE_WINDOW_S, RATE_MIN_HZ, RATE_MIN_SHARE = 10, 1.0, 0.8   # NET0040: ≥80% số giây trong 10 giây đạt ≥1 Hz


def rfc3339(t: dt.datetime | float) -> dict:
    if isinstance(t, (int, float)):
        t = dt.datetime.fromtimestamp(t, dt.timezone.utc)
    return {"value": t.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), "format": "RFC3339"}


def parse_time(v) -> dt.datetime:
    """Thời điểm của API kiểm thử: chuỗi RFC 3339 hoặc {value, format}."""
    if isinstance(v, dict):
        v = v.get("value")
    if not isinstance(v, str):
        raise ValueError(f"thời điểm không hợp lệ: {v!r}")
    t = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


FIX_3D = ("3d", "dgps", "rtk_float", "rtk_fixed")   # I-07 gnss.fixType có định vị 3D


def accuracy_h(hdop: float | None, fix_type: str | None) -> str:
    """Bậc độ chính xác ngang F3411 từ HDOP (ước lượng 95% ≈ HDOP × 5 m). Không có định vị 3D thì không biết."""
    if hdop is None or fix_type not in FIX_3D or hdop >= 50:
        return "HAUnknown"
    m = hdop * 5.0
    for lim, code in ((1, "HA1m"), (3, "HA3m"), (10, "HA10m"), (30, "HA30m"), (92.6, "HA05NM")):
        if m < lim:
            return code
    return "HAUnknown"


def parse_view(view: str) -> tuple[float, float, float, float]:
    """`lat1,lng1,lat2,lng2` → (lat_lo, lng_lo, lat_hi, lng_hi)."""
    parts = [float(x) for x in view.split(",")]
    if len(parts) != 4 or not all(math.isfinite(x) for x in parts):
        raise ValueError("view phải có 4 số lat1,lng1,lat2,lng2")
    la1, lo1, la2, lo2 = parts
    if not (-90 <= la1 <= 90 and -90 <= la2 <= 90 and -180 <= lo1 <= 180 and -180 <= lo2 <= 180):
        raise ValueError("toạ độ ngoài phạm vi")
    return min(la1, la2), min(lo1, lo2), max(la1, la2), max(lo1, lo2)


def diagonal_km(rect: tuple[float, float, float, float]) -> float:
    return geo.distance_m((rect[1], rect[0]), (rect[3], rect[2])) / 1000.0


def _inside(rect, pos: dict) -> bool:
    return rect[0] <= pos["lat"] <= rect[2] and rect[1] <= pos["lng"] <= rect[3]


@dataclass
class Track:
    """Vết một chuyến: các trạng thái F3411 (RIDAircraftState) theo thời gian tăng dần, kèm `_t` (giây epoch)."""
    rid_id: str
    states: deque = field(default_factory=lambda: deque(maxlen=2000))
    details: list = field(default_factory=list)       # [(hiệu lực từ, RIDFlightDetails)]
    aircraft_type: str = "NotDeclared"
    simulated: bool = False
    flight_id: uuid.UUID | None = None

    def details_at(self, now: float) -> dict | None:
        best = None
        for t, d in self.details:
            if t <= now and (best is None or t >= best[0]):
                best = (t, d)
        return best[1] if best else None

    def last_t(self) -> float | None:
        return self.states[-1]["_t"] if self.states else None


def _public(state: dict) -> dict:
    return {k: v for k, v in state.items() if not k.startswith("_")}


def report(track: Track, rect, now: float, recent_s: float) -> dict | None:
    """RIDFlight của một vết trong khung nhìn (NET0260, NET0270, NET0320). Chọn điểm như mock_uss của InterUSS: điểm trong khung,
    cộng điểm liền trước khi đi vào và điểm liền sau khi đi ra, trong 60 giây gần nhất và không ở tương lai."""
    det = track.details_at(now)
    if det is None:
        return None
    chosen, prev, was_in, was_out = [], None, False, False
    for st in track.states:
        if st["_t"] < now - NEAR_RT_S or st["_t"] > now:
            continue
        inside = _inside(rect, st["position"])
        if inside:
            if was_out and prev is not None:
                chosen.append(prev)
            chosen.append(st)
            was_in, was_out = True, False
        else:
            if was_in:
                chosen.append(st)
            was_in, was_out = False, True
        prev = st
    if not chosen:
        return None
    out = {"id": det["id"], "aircraft_type": track.aircraft_type, "current_state": _public(chosen[-1]),
           "simulated": track.simulated}
    if recent_s > 0:
        out["recent_positions"] = [{"time": st["timestamp"], "position": st["position"]} for st in chosen
                                   if now - st["_t"] <= recent_s]
    return out


@dataclass
class TestRecord:
    version: str
    flights: list            # requested_flights như nhận
    tracks: list             # Track đã chuyển
    isa_id: uuid.UUID | None = None


class RidError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


class RidService:
    def __init__(self, sm: sessionmaker[Session], settings, *, operations, airspace, registry, audit, uss, monitor=None):
        self.sm, self.s, self.operations, self.airspace, self.registry, self.audit = sm, settings, operations, airspace, registry, audit
        self.uss, self.monitor = uss, monitor
        self.lock = threading.RLock()
        self.tracks: dict[uuid.UUID, Track] = {}          # chuyến B1
        self.tests: dict[str, TestRecord] = {}            # chuyến thử theo test_id
        self.idem: dict[str, tuple[int, dict]] = {}       # băm yêu cầu nạp → phản hồi (yêu cầu lặp lại)
        self.user_notifications: deque[dict] = deque(maxlen=2000)
        self._slow: set[uuid.UUID] = set()
        self._last_tick = 0.0
        self._last_orphan_scan = 0.0

    @property
    def dss(self):
        return self.uss.dss

    def base_url(self) -> str:
        return self.s.uss_base_url.rstrip("/") + "/rid/v2"

    # ---------- nguồn dữ liệu: telemetry chuyến B1 ----------

    def _details(self, flight: dict, rid_id: str) -> dict:
        d: dict = {"id": rid_id, "uas_id": {"serial_number": flight.get("uas_id") or "", "registration_id": "", "utm_id": rid_id}}
        info = self.registry.rid_identity(flight.get("uas_id")) if self.registry is not None else None
        if info:
            d["uas_id"]["registration_id"] = info.get("registration_id") or ""
            if info.get("operator_id"):
                d["operator_id"] = info["operator_id"]
        if flight.get("request_ref"):
            d["operation_description"] = f"Hành lang Tây Ninh {flight['request_ref']}"
        return d

    def observe(self, flight: dict, row: dict) -> None:
        """Một mẫu telemetry trực tiếp của chuyến B1 (gọi từ giám sát). Bỏ qua phiên kiểm tra CT."""
        if not self.s.uss_enabled or flight.get("ct_session"):
            return
        fid = flight["id"]
        t = row["t_source"].timestamp()
        with self.lock:
            tr = self.tracks.get(fid)
            if tr is None:
                rid_id = str(uuid.uuid5(RID_NS, str(fid)))
                tr = Track(rid_id, flight_id=fid)
                tr.details.append((0.0, self._details({**flight, "uas_id": row.get("uas_id") or flight.get("uas_id")}, rid_id)))
                self.tracks[fid] = tr
            last = tr.last_t()
            if last is not None and t < last + self.s.rid_min_interval_s - 0.01:
                return
            amsl = row.get("alt_amsl")
            pos = {"lat": round(row["lat"], 7), "lng": round(row["lon"], 7),
                   "alt": round(amsl + self.s.geoid_undulation_m, 1) if amsl is not None else -1000,
                   "accuracy_h": accuracy_h(row.get("hdop"), row.get("fix_type")), "accuracy_v": "VAUnknown",
                   "extrapolated": False}
            if row.get("alt_agl") is not None:
                pos["height"] = {"distance": round(row["alt_agl"], 1), "reference": "GroundLevel"}
            track = row.get("track")
            tr.states.append({
                "_t": t, "timestamp": rfc3339(row["t_source"]), "timestamp_accuracy": self.s.rid_timestamp_accuracy_s,
                "operational_status": "Airborne" if row.get("armed") else "Ground", "position": pos,
                "track": round(track % 360, 1) if track is not None else 361,
                "speed": round(min(row["ground_speed"], 254.25), 2) if row.get("ground_speed") is not None else 255,
                "speed_accuracy": "SAUnknown",
                "vertical_speed": round(max(-62, min(62, row["vertical_speed"])), 1) if row.get("vertical_speed") is not None else 63,
            })
            while tr.states and tr.states[0]["_t"] < t - NEAR_RT_S - 10:
                tr.states.popleft()

    # ---------- bên hiển thị hỏi ----------

    def all_tracks(self, now: float) -> list[Track]:
        with self.lock:
            out = list(self.tracks.values())
            for rec in self.tests.values():
                out += rec.tracks
        return out

    def flights(self, view: str, recent_s: float = 0.0) -> dict:
        try:
            rect = parse_view(view)
        except ValueError as e:
            raise RidError(400, f"view không hợp lệ: {e}")
        if not 0 <= recent_s <= NEAR_RT_S:
            raise RidError(400, "recent_positions_duration phải trong khoảng 0..60")
        d = diagonal_km(rect)
        if d > MAX_DIAGONAL_KM:
            raise RidError(413, f"đường chéo khung nhìn {d:.2f} km vượt {MAX_DIAGONAL_KM} km")
        now = time.time()
        with self.lock:
            flights = [f for tr in self.all_tracks(now) if (f := report(tr, rect, now, recent_s)) is not None]
        return {"timestamp": rfc3339(now), "flights": flights}

    def flight_details(self, rid_id: str) -> dict | None:
        now = time.time()
        with self.lock:
            for tr in self.all_tracks(now):
                det = tr.details_at(now)
                if det is not None and det["id"] == rid_id:
                    return {"details": det}
        return None

    # ---------- ISA ----------

    def _notify(self, isa_id: str, subscribers: list, isa: dict | None, extents: dict) -> list[str]:
        """Báo bên hiển thị đã đăng ký theo dõi (PutIdentificationServiceAreaNotificationParameters). Trả các lỗi gặp phải."""
        failed = []
        for sub in subscribers or []:
            body = {"subscriptions": sub.get("subscriptions", []), "extents": extents}
            if isa is not None:
                body["service_area"] = isa
            try:
                code = self.dss.uss_post(sub["url"], f"/uss/identification_service_areas/{isa_id}", body, SCOPE_RID_SP)
                if code >= 300:
                    failed.append(f"{sub['url']}: HTTP {code}")
            except Exception as e:  # noqa: BLE001  một bên hiển thị lỗi không chặn bên khác
                failed.append(f"{sub['url']}: {e}")
        if failed:
            log.warning("thông báo ISA %s: %s", isa_id, "; ".join(failed))
        return failed

    def _put_isa(self, s: Session, sa: ServiceArea, extents: dict) -> list[str]:
        res = self.dss.put_isa(str(sa.id), extents, self.base_url(), sa.version)
        isa = res["service_area"]
        sa.version, sa.extents, sa.last_error = isa["version"], extents, None
        sa.time_end = parse_time(extents["time_end"])
        s.commit()
        return self._notify(str(sa.id), res.get("subscribers", []), isa, extents)

    def _delete_isa(self, s: Session, sa: ServiceArea, now: dt.datetime) -> list[str]:
        failed: list[str] = []
        if sa.version:
            try:
                res = self.dss.delete_isa(str(sa.id), sa.version)
                failed = self._notify(str(sa.id), res.get("subscribers", []), None, sa.extents)
            except DssError as e:
                if e.status != 404:
                    raise
        sa.ended_at = now
        s.commit()
        return failed

    def _block_extents(self, block_id: str, time_end: dt.datetime) -> dict:
        b = self.airspace.block_extents().get(block_id)
        if b is None:
            raise ValueError(f"không có khối {block_id}")
        g = b["geometry"]
        ring = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
        if ring[0] == ring[-1]:
            ring = ring[:-1]
        return {"volume": {"outline_polygon": {"vertices": [{"lat": round(la, 7), "lng": round(lo, 7)} for lo, la, *_ in ring]},
                           "altitude_lower": {"value": round(self.uss.to_w84(b["floor_m"], b["floor_ref"]), 1), "reference": "W84",
                                              "units": "M"},
                           "altitude_upper": {"value": round(self.uss.to_w84(b["ceiling_m"], b["ceiling_ref"]), 1),
                                              "reference": "W84", "units": "M"}},
                "time_end": rfc3339(time_end)}

    def sync(self, now: dt.datetime | None = None) -> dict:
        """Đồng bộ ISA của chuyến B1 với DSS: tạo cho chuyến được cho phép hoặc đang bay, kéo dài khi gần hết hạn, xoá khi chuyến
        đã xong và điểm cuối cũ hơn 60 giây."""
        now = now or dt.datetime.now(dt.timezone.utc)
        horizon = dt.timedelta(minutes=self.s.rid_isa_horizon_min)
        flights = {f["id"]: f for f in self.operations.in_states(ISA_STATES) if f["block_ids"]}
        done = {"created": 0, "extended": 0, "deleted": 0, "errors": 0}
        with self.lock, self.sm() as s:
            live = s.scalars(select(ServiceArea).where(ServiceArea.kind == "b1", ServiceArea.ended_at.is_(None))).all()
            have = {(sa.flight_id, sa.block_id): sa for sa in live}
            for fid, f in flights.items():
                want_end = max(f["ends_at"] or now, now + horizon) + dt.timedelta(seconds=ISA_TAIL_S)
                for bid in f["block_ids"]:
                    sa = have.pop((fid, bid), None)
                    if sa is not None and sa.version and sa.time_end and sa.time_end > now + horizon / 2:
                        continue
                    try:
                        if sa is None:
                            sa = ServiceArea(id=uuid.uuid4(), kind="b1", flight_id=fid, block_id=bid, extents={})
                            s.add(sa)
                        created = sa.version is None
                        self._put_isa(s, sa, self._block_extents(bid, want_end))
                        done["created" if created else "extended"] += 1
                        if created:
                            self.audit.record(SYSTEM, "rid.isa.create", target_type="flight", target_id=fid,
                                              detail={"isa": str(sa.id), "block_id": bid})
                    except (DssError, OSError, ValueError, KeyError) as e:
                        s.rollback()
                        done["errors"] += 1
                        self._error(s, sa, e)
            # ISA còn lại: chuyến không còn được phép hoặc đang bay
            for (fid, _bid), sa in have.items():
                tr = self.tracks.get(fid)
                last = tr.last_t() if tr else None
                if last is not None and time.time() - last < ISA_TAIL_S:
                    continue
                try:
                    self._delete_isa(s, sa, now)
                    done["deleted"] += 1
                except (DssError, OSError) as e:
                    s.rollback()
                    done["errors"] += 1
                    self._error(s, sa, e)
        return done

    def remove_orphans(self) -> int:
        """Xoá ISA mang địa chỉ của B1 trên các khối hành lang mà CSDL không biết hoặc đã kết thúc (sau khi khôi phục CSDL, hoặc
        lần xoá trước không tới DSS). Không xoá thì DSS vẫn chỉ bên hiển thị tới B1 cho tới khi ISA hết hạn."""
        removed = 0
        with self.lock, self.sm() as s:
            live = {str(x) for x in s.scalars(select(ServiceArea.id).where(ServiceArea.ended_at.is_(None)))}
            seen: set[str] = set()
            for bid in self.airspace.block_extents():
                vol = self._block_extents(bid, dt.datetime.now(dt.timezone.utc))["volume"]["outline_polygon"]["vertices"]
                for x in self.dss.search_isas([(v["lat"], v["lng"]) for v in vol]):
                    if x["id"] in seen or x["id"] in live or (x.get("uss_base_url") or "").rstrip("/") != self.base_url():
                        continue
                    seen.add(x["id"])
                    try:
                        res = self.dss.delete_isa(x["id"], x["version"])
                        self._notify(x["id"], res.get("subscribers", []), None, {"volume": {"outline_polygon": {"vertices": vol}}})
                        removed += 1
                        self.audit.record(SYSTEM, "rid.isa.orphan_removed", target_type="isa", target_id=x["id"])
                    except DssError as e:
                        if e.status != 404:
                            log.warning("xoá ISA mồ côi %s: %s", x["id"], e)
        if removed:
            log.warning("đã xoá %d ISA mồ côi của B1 khỏi DSS", removed)
        return removed

    def _error(self, s: Session, sa: ServiceArea | None, e: Exception) -> None:
        log.warning("ISA %s: %s", sa.id if sa else "?", e)
        if sa is not None and sa.version is not None:
            row = s.get(ServiceArea, sa.id)
            if row is not None:
                row.last_error = str(e)[:2000]
                s.commit()

    # ---------- tốc độ cập nhật (NET0040) ----------

    @staticmethod
    def slow_windows(times: list[float]) -> list[float]:
        """Các thời điểm (giây epoch) cửa sổ 10 giây có dưới 80% số giây đạt ≥1 Hz, tính tốc độ mỗi giây là trung bình trượt 3 giây
        như bộ kiểm thử InterUSS. Bỏ qua khi vết ngắn hơn cửa sổ."""
        if len(times) < 2:
            return []
        times = sorted(times)
        start = times[0]
        buckets: dict[int, int] = {}
        for t in times:
            buckets[int(t - start)] = buckets.get(int(t - start), 0) + 1
        last = int(times[-1] - start)
        rates = [(buckets.get(b, 0) + buckets.get(b - 1, 0) + buckets.get(b - 2, 0)) / 3.0 for b in range(2, last + 1)]
        out = []
        for w in range(0, len(rates) - RATE_WINDOW_S):
            ok = sum(1 for r in rates[w:w + RATE_WINDOW_S] if r >= RATE_MIN_HZ)
            if ok < RATE_MIN_SHARE * RATE_WINDOW_S:
                out.append(start + w + 2 + RATE_WINDOW_S)
        return out

    @staticmethod
    def live_slow(times: list[float], now: float) -> bool:
        """10 giây gần nhất có dưới 80% số giây đạt ≥1 Hz (trung bình trượt 3 giây)? Chưa đủ 13 giây dữ liệu thì chưa xét."""
        if not times or min(times) > now - RATE_WINDOW_S - 3:
            return False
        ok = sum(1 for k in range(RATE_WINDOW_S) if sum(1 for t in times if now - k - 3 < t <= now - k) / 3.0 >= RATE_MIN_HZ)
        return ok < RATE_MIN_SHARE * RATE_WINDOW_S

    def note(self, message: str, at: float | None = None) -> None:
        self.user_notifications.append({"observed_at": {"value": rfc3339(at or time.time())["value"]}, "message": message,
                                        "_t": at or time.time()})

    def check_rates(self, now: float | None = None) -> None:
        """Chuyến B1 đang bay: tốc độ Remote ID 10 giây gần nhất dưới chỉ tiêu thì mở cảnh báo RID_SLOW, đủ lại thì đóng."""
        if self.monitor is None:
            return
        now = now or time.time()
        flying = {f["id"] for f in self.operations.in_states(("airborne",))}
        with self.lock:
            snap = {fid: [st["_t"] for st in tr.states] for fid, tr in self.tracks.items()}
        for fid in flying:
            times = snap.get(fid)
            if not times:
                continue   # chưa có telemetry: cảnh báo mất telemetry của giám sát lo
            slow = self.live_slow(times, now)
            if slow and fid not in self._slow:
                self._slow.add(fid)
                msg = "Remote ID cập nhật dưới 1 Hz trong 10 giây gần nhất (F3411 NET0040)"
                self.monitor.raise_condition(rules.Condition("RID_SLOW", "warning", msg), fid)
                self.note(f"{msg}: chuyến {fid}")
            elif not slow and fid in self._slow:
                self._slow.discard(fid)
                self.monitor.resolve_condition(fid, "RID_SLOW", None)

    # ---------- việc định kỳ ----------

    def tick(self) -> None:
        if not self.s.uss_enabled:
            return
        if time.monotonic() - self._last_tick < self.s.uss_sync_s:
            return
        self._last_tick = time.monotonic()
        try:
            if time.monotonic() - self._last_orphan_scan >= ORPHAN_SCAN_S or not self._last_orphan_scan:
                self._last_orphan_scan = time.monotonic()
                self.remove_orphans()
            self.sync()
            self.check_rates()
        except Exception as e:  # noqa: BLE001
            log.warning("đồng bộ Remote ID: %s", e)
        cutoff = time.time() - TRACK_KEEP_S
        with self.lock:
            for fid in [k for k, tr in self.tracks.items() if (tr.last_t() or 0) < cutoff]:
                del self.tracks[fid]
            while self.user_notifications and self.user_notifications[0]["_t"] < time.time() - 86400:
                self.user_notifications.popleft()

    # ---------- giao diện kiểm thử InterUSS (rid/v1 injection) ----------

    @staticmethod
    def _state(raw: dict) -> dict | None:
        """RIDAircraftState của API nạp → trạng thái F3411-22a; None khi thiếu trường bắt buộc (bộ kiểm thử lọc như vậy)."""
        if any(raw.get(k) is None for k in MANDATORY_STATE):
            return None
        p = raw["position"]
        if not isinstance(p, dict) or any(p.get(k) is None for k in MANDATORY_POSITION):
            return None
        t = parse_time(raw["timestamp"])
        pos = {k: p[k] for k in ("lat", "lng", "alt", "accuracy_h", "accuracy_v", "extrapolated", "pressure_altitude", "height")
               if p.get(k) is not None}
        if "height" not in pos and raw.get("height") is not None:
            pos["height"] = raw["height"]
        st = {"_t": t.timestamp(), "timestamp": rfc3339(t), "timestamp_accuracy": raw["timestamp_accuracy"], "position": pos,
              "track": raw["track"], "speed": raw["speed"], "speed_accuracy": raw["speed_accuracy"],
              "vertical_speed": raw["vertical_speed"]}
        if raw.get("operational_status") is not None:
            st["operational_status"] = raw["operational_status"]
        return st

    @staticmethod
    def _test_details(d: dict) -> dict:
        out = {"id": d["id"], "uas_id": d.get("uas_id") or {"serial_number": d.get("serial_number") or "",
                                                            "registration_id": d.get("registration_number") or "",
                                                            "utm_id": d["id"]}}
        for k in ("operator_id", "operation_description", "auth_data", "eu_classification"):
            if d.get(k) is not None:
                out[k] = d[k]
        if d.get("operator_location"):
            loc = {"position": d["operator_location"]}
            alt = d.get("operator_altitude")
            if alt:
                loc["altitude"] = {"value": alt["altitude"]["value"] if isinstance(alt.get("altitude"), dict) else alt.get("altitude"),
                                   "reference": "W84", "units": "M"}
                if alt.get("altitude_type"):
                    loc["altitude_type"] = alt["altitude_type"]
            out["operator_location"] = loc
        return out

    def _notify_missing(self, flights: list[dict]) -> None:
        for f in flights:
            for i, raw in enumerate(f.get("telemetry") or []):
                try:
                    at = parse_time(raw["timestamp"]).timestamp() if raw.get("timestamp") else time.time()
                except ValueError:
                    at = time.time()
                for k in MANDATORY_STATE:
                    if raw.get(k) is None:
                        self.note(f"Flight #{f.get('injection_id')}, Telemetry #{i}, missing field {k}", at)
                if isinstance(raw.get("position"), dict):
                    for k in MANDATORY_POSITION:
                        if raw["position"].get(k) is None:
                            self.note(f"Flight #{f.get('injection_id')}, Telemetry #{i}, missing field position.{k}", at)

    def create_test(self, test_id: str, body: dict) -> tuple[int, dict]:
        key = hashlib.sha256((test_id + json.dumps(body, sort_keys=True)).encode()).hexdigest()
        with self.lock:
            if key in self.idem:
                return self.idem[key]
            flights = body.get("requested_flights")
            if not isinstance(flights, list):
                raise RidError(400, "thiếu requested_flights")
            tracks, all_pos, t0, t1 = [], [], None, None
            try:
                for f in flights:
                    states = [st for raw in f.get("telemetry") or [] if (st := self._state(raw)) is not None]
                    states.sort(key=lambda st: st["_t"])
                    tr = Track(rid_id=str(f.get("injection_id")), simulated=True,
                               aircraft_type=f.get("aircraft_type") or "NotDeclared")
                    tr.states = deque(states)
                    tr.details = [(parse_time(r["effective_after"]).timestamp(), self._test_details(r["details"]))
                                  for r in f.get("details_responses") or []]
                    tracks.append(tr)
                    for st in states:
                        all_pos.append(st["position"])
                        t0 = st["_t"] if t0 is None else min(t0, st["_t"])
                        t1 = st["_t"] if t1 is None else max(t1, st["_t"])
            except (KeyError, TypeError, ValueError) as e:
                raise RidError(400, f"dữ liệu nạp không hợp lệ: {e}")
            rec = TestRecord(version=str(uuid.uuid4()), flights=flights, tracks=tracks)
            if all_pos:
                lat = [p["lat"] for p in all_pos]
                lng = [p["lng"] for p in all_pos]
                extents = {"volume": {"outline_polygon": {"vertices": [
                    {"lat": min(lat), "lng": min(lng)}, {"lat": min(lat), "lng": max(lng)},
                    {"lat": max(lat), "lng": max(lng)}, {"lat": max(lat), "lng": min(lng)}]},
                    "altitude_lower": {"value": TEST_ALT[0], "reference": "W84", "units": "M"},
                    "altitude_upper": {"value": TEST_ALT[1], "reference": "W84", "units": "M"}},
                    "time_start": rfc3339(t0), "time_end": rfc3339(t1 + ISA_TAIL_S)}
                with self.sm() as s:
                    sa = ServiceArea(id=uuid.uuid4(), kind="test", test_id=test_id, extents=extents)
                    s.add(sa)
                    try:
                        failed = self._put_isa(s, sa, extents)
                    except (DssError, OSError, KeyError) as e:
                        s.rollback()
                        raise RidError(412, f"không tạo được ISA ở DSS: {e}")
                    rec.isa_id = sa.id
                if failed:
                    raise RidError(412, "không báo được bên hiển thị: " + "; ".join(failed))
            for tr in tracks:
                for at in self.slow_windows([st["_t"] for st in tr.states]):
                    self.note("Insufficient update rate", at)
            self._notify_missing(flights)
            self.tests[test_id] = rec
            out = (200, {"version": rec.version, "injected_flights": flights})
            self.idem[key] = out
            self.audit.record(SYSTEM, "rid.test.create", target_type="rid_test", target_id=test_id,
                              detail={"flights": len(flights), "isa": str(rec.isa_id) if rec.isa_id else None})
            return out

    def delete_test(self, test_id: str, version: str) -> dict:
        with self.lock:
            rec = self.tests.get(test_id)
            if rec is None or rec.version != version:
                raise RidError(404, f"không có lần nạp {test_id} phiên bản {version}")
            if rec.isa_id is not None:
                with self.sm() as s:
                    sa = s.get(ServiceArea, rec.isa_id)
                    if sa is not None and sa.ended_at is None:
                        try:
                            self._delete_isa(s, sa, dt.datetime.now(dt.timezone.utc))
                        except (DssError, OSError) as e:
                            raise RidError(412, f"không xoá được ISA ở DSS: {e}")
            del self.tests[test_id]
            self.idem = {k: v for k, v in self.idem.items() if v[1].get("version") != version}
            return {"version": rec.version, "injected_flights": rec.flights}

    def notifications(self, after: dt.datetime, before: dt.datetime | None) -> list[dict]:
        now = time.time()
        hi = min(now, before.timestamp()) if before else now
        with self.lock:
            return [{k: v for k, v in n.items() if not k.startswith("_")} for n in self.user_notifications
                    if after.timestamp() <= n["_t"] <= hi]
