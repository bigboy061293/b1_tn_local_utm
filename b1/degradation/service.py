"""Các mức suy giảm L1–L4 (Đặc tả Mục 8.4, AT-09).

Mức của từng trạm do dịch vụ thu dữ liệu trạm tính từ bản ghi trạng thái và thời điểm nhận cuối (L0, L1 4G/5G, L2 mất
tín hiệu, L4 chạy bộ lưu điện). Dịch vụ này làm phần hành vi bắt buộc:

- **Chính sách cắt giảm** cho từng trạm (`policy`), thứ tự cố định: cắt video trước, dữ liệu phụ trợ (giám sát phổ) sau, không
  bao giờ cắt dữ liệu an toàn. L1: video 1080p ≤2 Mbit/s, giữ dữ liệu an toàn 0,15 Mbit/s. L4: tắt camera, giám sát phổ. Trạm
  báo lại phiên bản đã áp; quá `degradation_policy_grace_s` chưa áp thì cảnh báo `STATION_POLICY`.
- **L2:** khoá xếp lịch chuyến mới qua chặng của trạm (các khối giáp trạm, `locked_blocks`) và cảnh báo chuyến đang bay trong các
  khối đó (`SEGMENT_DEGRADED`).
- **L4:** cảnh báo chuyến đang bay trong chặng nếu thời gian bộ lưu điện còn lại ít hơn thời gian bay còn lại.
- **L3** (máy chủ trung tâm hỏng) do trạm tự xử lý: ghi tại trạm, màn hình vận hành tối thiểu tại trạm, gửi bù khi B1 chạy lại
  (`edge/`). Trong lúc đó B1 không chạy nên không xếp lịch được.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import pathlib
import threading
import time
import uuid

from b1.monitoring.rules import Condition

log = logging.getLogger(__name__)

ORDER = ["video", "auxiliary", "safety"]
SAFETY_KBPS = 150.0
VIDEO_1080P_KBPS = 2000.0
VIDEO_4K_KBPS = 25000.0
LEVEL_TEXT = {"L0": "bình thường", "L1": "4G/5G", "L2": "mất trạm", "L4": "bộ lưu điện", "unknown": "chưa có dữ liệu"}


def policy_for(level: str) -> dict:
    if level == "L1":
        p = {"video": {"mode": "1080p", "maxKbps": VIDEO_1080P_KBPS}, "camera": True, "spectrum": True,
             "reason": "L1: đường truyền 4G/5G, hạ video 4K xuống 1080p 2 Mbit/s, giữ dữ liệu an toàn 0,15 Mbit/s"}
    elif level == "L4":
        p = {"video": {"mode": "off", "maxKbps": 0.0}, "camera": False, "spectrum": False,
             "reason": "L4: chạy bộ lưu điện, tắt camera và giám sát phổ, giữ dữ liệu an toàn"}
    else:
        p = {"video": {"mode": "4k", "maxKbps": VIDEO_4K_KBPS}, "camera": True, "spectrum": True,
             "reason": "Bình thường" if level == "L0" else f"{level}: trạm không liên lạc, áp lại chính sách bình thường khi có tín hiệu"}
    p.update(level=level, safety={"minKbps": SAFETY_KBPS, "cut": False}, order=ORDER)
    p["version"] = hashlib.sha256(json.dumps({k: p[k] for k in ("level", "video", "camera", "spectrum")},
                                             sort_keys=True).encode()).hexdigest()[:12]
    return p


class DegradationService:
    def __init__(self, settings, *, surveillance, airspace, monitor):
        self.s, self.surveillance, self.airspace, self.monitor = settings, surveillance, airspace, monitor
        st = json.loads((pathlib.Path(settings.corridor_dir) / "ris_stations.geojson").read_text(encoding="utf-8"))["features"]
        self.station_km = {f["properties"]["name"]: float(f["properties"]["km_on_centerline"]) for f in st}
        self._blocks: dict[str, tuple[float, float]] | None = None
        self.lock = threading.Lock()
        self._policy_since: dict[str, tuple[str, float]] = {}  # trạm → (phiên bản, lúc đổi, đồng hồ đơn điệu)
        self._level_since: dict[str, tuple[str, str]] = {}      # trạm → (mức, lúc đổi ISO)
        self._last_tick = 0.0

    # ---------- chặng ----------

    def blocks_km(self) -> dict[str, tuple[float, float]]:
        if self._blocks is None:
            # vùng bay khu vực không dựa vào trạm RIS (Network Remote ID, telemetry di động): không khoá theo trạm
            self._blocks = {b["id"]: (b["km_start"], b["km_end"]) for b in self.airspace.state() if b.get("kind", "corridor") == "corridor"}
        return self._blocks

    def segment(self, station_id: str) -> list[str]:
        """Các khối giáp trạm: chuyến qua các khối này dựa vào vùng phủ của trạm."""
        km = self.station_km.get(station_id)
        if km is None:
            return []
        return sorted(b for b, (a, z) in self.blocks_km().items() if a - 1e-6 <= km <= z + 1e-6)

    # ---------- trạng thái ----------

    def _levels(self) -> list[dict]:
        out = []
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        for x in self.surveillance.stations():
            sid, lv = x["station_id"], x["level"]
            prev = self._level_since.get(sid)
            if prev is None or prev[0] != lv:
                self._level_since[sid] = (lv, now)
            out.append({**x, "since": self._level_since[sid][1]})
        return out

    def locked_blocks(self, stations: list[dict] | None = None) -> dict[str, list[str]]:
        """Khối bị khoá xếp lịch → các trạm L2 gây khoá."""
        out: dict[str, list[str]] = {}
        for x in stations if stations is not None else self.surveillance.stations():
            if x["level"] == "L2":
                for b in self.segment(x["station_id"]):
                    out.setdefault(b, []).append(x["station_id"])
        return out

    def segment_lock(self, block_ids: list[str], start=None, end=None) -> str | None:
        """Móc cho xếp lịch: trả lý do khi một khối của yêu cầu đang bị khoá do mất trạm (L2)."""
        locked = self.locked_blocks()
        hit = sorted({s for b in block_ids for s in locked.get(b, [])})
        return f"Mất trạm {', '.join(hit)} (L2): khoá xếp lịch chuyến mới qua chặng" if hit else None

    def policy(self, station_id: str) -> dict:
        lv = next((x["level"] for x in self.surveillance.stations() if x["station_id"] == station_id), "unknown")
        return {"stationId": station_id, **policy_for(lv)}

    def state(self) -> dict:
        with self.lock:
            stations = self._levels()
        locked = self.locked_blocks(stations)
        items = []
        for x in stations:
            pol = policy_for(x["level"])
            st = x.get("status") or {}
            applied = st.get("policyVersion")
            items.append({"station_id": x["station_id"], "level": x["level"], "level_text": LEVEL_TEXT.get(x["level"], x["level"]),
                          "since": x["since"], "last_seen_s": x["last_seen_s"], "segment": self.segment(x["station_id"]),
                          "policy": pol, "applied_version": applied,
                          "policy_applied": applied == pol["version"] if x["level"] not in ("L2", "unknown") else None,
                          "ups_minutes_left": st.get("upsMinutesLeft"), "safety_kbps": st.get("safetyKbps"),
                          "video_mode": st.get("videoMode"), "camera_on": st.get("cameraOn"), "spectrum_on": st.get("spectrumOn"),
                          "buffered_records": st.get("bufferedRecords")})
        worst = max((x["level"] for x in stations if x["level"] != "unknown"), default="L0",
                    key=lambda v: {"L0": 0, "L1": 1, "L4": 2, "L2": 3}.get(v, 0))
        return {"corridor_level": worst, "stations": items, "locked_blocks": locked, "order": ORDER}

    # ---------- kiểm định kỳ ----------

    def tick(self) -> None:
        """Gọi theo vòng kiểm của giám sát; thực chạy tối đa mỗi giây."""
        now_m = time.monotonic()
        if now_m - self._last_tick < 1.0:
            return
        self._last_tick = now_m
        try:
            self._tick(now_m)
        except Exception:  # noqa: BLE001
            log.exception("kiểm suy giảm lỗi")

    def _tick(self, now_m: float) -> None:
        stations = self.surveillance.stations()
        grace = self.s.degradation_policy_grace_s
        # Trạm chưa áp chính sách
        for x in stations:
            sid, lv = x["station_id"], x["level"]
            if lv in ("L2", "unknown"):
                self._policy_since.pop(sid, None)
                if self.monitor.is_open(None, "STATION_POLICY", sid):
                    self.monitor.resolve_condition(None, "STATION_POLICY", sid)
                continue
            pol = policy_for(lv)
            prev = self._policy_since.get(sid)
            if prev is None or prev[0] != pol["version"]:
                self._policy_since[sid] = (pol["version"], now_m)
                prev = self._policy_since[sid]
            applied = (x.get("status") or {}).get("policyVersion")
            if applied == pol["version"] or applied is None and lv == "L0":
                if self.monitor.is_open(None, "STATION_POLICY", sid):
                    self.monitor.resolve_condition(None, "STATION_POLICY", sid)
            elif now_m - prev[1] > grace:
                self.monitor.raise_condition(Condition("STATION_POLICY", "warning",
                                                       f"Trạm {sid} chưa áp chính sách cắt giảm {lv} sau {now_m - prev[1]:.0f} giây",
                                                       subject=sid, data={"station": sid, "level": lv, "want": pol["version"],
                                                                          "applied": applied}), None)
        # Chuyến đang bay trong chặng suy giảm
        locked = self.locked_blocks(stations)
        ups = {x["station_id"]: (x.get("status") or {}).get("upsMinutesLeft") for x in stations if x["level"] == "L4"}
        now = dt.datetime.now(dt.timezone.utc)
        for f in self.monitor.live_flights():
            if f.get("state") != "airborne":
                continue
            fid, blocks = uuid.UUID(f["flight_id"]), set(f.get("block_ids") or [])
            ref = f.get("request_ref") or f.get("uas_id")
            hit = sorted({s for b in blocks for s in locked.get(b, [])})
            for sid in {s for v in locked.values() for s in v} | {k for k, _ in self._open_segment(fid)}:
                if sid in hit:
                    self.monitor.raise_condition(Condition(
                        "SEGMENT_DEGRADED", "warning", f"Chuyến {ref}: mất trạm {sid} (L2) ở chặng {', '.join(self.segment(sid))}; "
                        "giảm giám sát, chuẩn bị phương án dừng", subject=sid, data={"station": sid, "level": "L2"}), fid)
                elif self.monitor.is_open(fid, "SEGMENT_DEGRADED", sid):
                    self.monitor.resolve_condition(fid, "SEGMENT_DEGRADED", sid)
            ends = self._ends_at(fid)
            remaining_min = (ends - now).total_seconds() / 60 if ends else None
            for sid, mins in ups.items():
                if mins is None or remaining_min is None or not blocks & set(self.segment(sid)):
                    continue
                key = f"{sid}:ups"
                if mins < remaining_min:
                    self.monitor.raise_condition(Condition(
                        "SEGMENT_DEGRADED", "warning", f"Chuyến {ref}: trạm {sid} chạy bộ lưu điện còn {mins:.0f} phút, ít hơn "
                        f"{remaining_min:.0f} phút bay còn lại (L4)", subject=key, data={"station": sid, "level": "L4",
                                                                                    "ups_minutes_left": mins}), fid)
                elif self.monitor.is_open(fid, "SEGMENT_DEGRADED", key):
                    self.monitor.resolve_condition(fid, "SEGMENT_DEGRADED", key)
            for sid in self.station_km:
                key = f"{sid}:ups"
                if sid not in ups and self.monitor.is_open(fid, "SEGMENT_DEGRADED", key):
                    self.monitor.resolve_condition(fid, "SEGMENT_DEGRADED", key)

    def _open_segment(self, fid: uuid.UUID) -> list[tuple[str, None]]:
        return [(sid, None) for sid in self.station_km if self.monitor.is_open(fid, "SEGMENT_DEGRADED", sid)]

    def _ends_at(self, fid: uuid.UUID) -> dt.datetime | None:
        f = self.monitor.operations.flight(fid) if getattr(self.monitor, "operations", None) else None
        return f["ends_at"] if f else None
