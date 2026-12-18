"""Rủi ro thời tiết (Mục 4.5, F-02, F-04): so giới hạn của từng phương tiện với số liệu thời tiết theo đoạn tuyến và lớp độ cao.

Kết quả: `go` (được bay), `caution` (thận trọng), `no_go` (không bay), kèm từng tham số quyết định.

- **Nguồn số liệu:** bản ghi `weather` của trạm RIS (I-06), mỗi bản ghi có nhãn `measured` (số đo), `interpolated` (nội suy),
  `extrapolated` (ngoại suy) hoặc `forecast` (dự báo; `time.tSource` là giờ dự báo có hiệu lực).
- **Đoạn tuyến:** mỗi khối dùng các trạm có Km trên tim tuyến trong khoảng Km của khối nới thêm `STATION_MARGIN_KM`; không có
  trạm nào thì dùng trạm gần nhất.
- **Lớp độ cao:** trạm có nhiều độ cao đo thì chọn bản ghi có `heightAglM` gần giữa tầng khai thác của khối nhất.
- **Quy tắc:**
  - vượt giới hạn: `no_go`, dù là số đo hay dự báo;
  - trong giới hạn nhưng sát (còn dưới `CAUTION_MARGIN` của giới hạn): `caution`;
  - trong giới hạn nhưng không phải số đo, hoặc số đo cũ hơn `STALE_S`: `caution`;
  - không có số liệu cho một tham số có giới hạn: `caution`;
  - kết quả chung là mức xấu nhất.
- **Giới hạn:** lấy `weather_limits` của phương tiện; khoá nào thiếu thì dùng giới hạn mặc định của hành lang [đề xuất].
"""
from __future__ import annotations

import datetime as dt
import json

RANK = {"go": 0, "caution": 1, "no_go": 2}
LABEL = {"go": "được bay", "caution": "thận trọng", "no_go": "không bay"}
KIND_LABEL = {"measured": "số đo", "interpolated": "nội suy", "extrapolated": "ngoại suy", "forecast": "dự báo"}

STATION_MARGIN_KM = 3.0
AREA_STATION_KM = 15.0  # vùng bay khu vực: trạm quan trắc trong bán kính này quanh trọng tâm vùng mới coi là đại diện [đề xuất]
STALE_S = 15 * 60
CAUTION_MARGIN = 0.2

# Giới hạn mặc định của hành lang khi phương tiện chưa khai [đề xuất, cần chốt cùng Trưởng bộ phận].
DEFAULT_LIMITS = {"maxWindMs": 10.0, "maxGustMs": 15.0, "maxRainMmH": 2.5, "minTempC": -10.0, "maxTempC": 45.0,
                  "minVisibilityM": 1500.0, "minCloudBaseM": 200.0, "minLightningKm": 10.0}

# tham số I-06 → (khoá giới hạn, "max" | "min", tên)
PARAMS = [
    ("windSpeedMs", "maxWindMs", "max", "Gió (m/s)"),
    ("windGustMs", "maxGustMs", "max", "Gió giật (m/s)"),
    ("rainMmH", "maxRainMmH", "max", "Mưa (mm/h)"),
    ("temperatureC", "maxTempC", "max", "Nhiệt độ cao (°C)"),
    ("temperatureC", "minTempC", "min", "Nhiệt độ thấp (°C)"),
    ("visibilityM", "minVisibilityM", "min", "Tầm nhìn (m)"),
    ("cloudBaseM", "minCloudBaseM", "min", "Chân mây (m)"),
    ("lightningKm", "minLightningKm", "min", "Sét gần nhất (km)"),
]


def worst(*xs: str) -> str:
    return max(xs, key=RANK.__getitem__) if xs else "go"


def effective_limits(aircraft_limits: dict | None) -> tuple[dict, list[str]]:
    """Giới hạn dùng để xét và danh sách khoá lấy từ mặc định của hành lang."""
    own = {k: float(v) for k, v in (aircraft_limits or {}).items() if k in DEFAULT_LIMITS and isinstance(v, (int, float))}
    return {**DEFAULT_LIMITS, **own}, sorted(k for k in DEFAULT_LIMITS if k not in own)


def judge(value: float, limit: float, sense: str) -> str:
    if sense == "max":
        if value > limit:
            return "no_go"
        return "caution" if value > limit * (1 - CAUTION_MARGIN) else "go"
    if value < limit:
        return "no_go"
    return "caution" if value < limit * (1 + CAUTION_MARGIN) else "go"


def assess_records(records: list[dict], limits: dict, now: dt.datetime) -> tuple[str, list[dict]]:
    """Xét một đoạn tuyến. `records`: bản ghi đã chọn của các trạm trong đoạn (mỗi phần tử có station_id, kind, t, data).
    Mỗi tham số lấy giá trị bất lợi nhất trong các bản ghi."""
    out = []
    for field, key, sense, name in PARAMS:
        cand = [r for r in records if isinstance(r["data"].get(field), (int, float))]
        if not cand:
            out.append({"param": field, "name": name, "limit_key": key, "limit": limits[key], "value": None, "status": "caution",
                        "why": "không có số liệu"})
            continue
        pick = max(cand, key=lambda r: r["data"][field]) if sense == "max" else min(cand, key=lambda r: r["data"][field])
        v = float(pick["data"][field])
        st = judge(v, limits[key], sense)
        why = "vượt giới hạn" if st == "no_go" else "sát giới hạn" if st == "caution" else "trong giới hạn"
        age = (now - pick["t"]).total_seconds() if pick["kind"] != "forecast" else None
        if st == "go" and pick["kind"] != "measured":
            st, why = "caution", f"trong giới hạn nhưng là {KIND_LABEL.get(pick['kind'], pick['kind'])}"
        elif st == "go" and age is not None and age > STALE_S:
            st, why = "caution", f"số đo cũ {age / 60:.0f} phút"
        out.append({"param": field, "name": name, "limit_key": key, "limit": limits[key], "value": v, "status": st, "why": why,
                    "kind": pick["kind"], "kind_label": KIND_LABEL.get(pick["kind"], pick["kind"]), "station_id": pick["station_id"],
                    "height_agl_m": pick["data"].get("heightAglM"), "t": pick["t"].isoformat(timespec="seconds"),
                    "age_s": None if age is None else round(age)})
    return worst(*(x["status"] for x in out)), out


class WeatherService:
    """Ghép đoạn tuyến (khối, trạm), số liệu thời tiết (dịch vụ thu dữ liệu trạm) và giới hạn phương tiện (dịch vụ đăng ký)."""

    def __init__(self, corridor_dir, *, airspace, surveillance, registry):
        from b1.monitoring.service import corridor_path
        self.airspace, self.surveillance, self.registry = airspace, surveillance, registry
        st = json.loads((corridor_path(corridor_dir) / "ris_stations.geojson").read_text(encoding="utf-8"))["features"]
        self.station_km = {f["properties"]["name"]: float(f["properties"].get("km_on_centerline", 0.0)) for f in st}
        self.station_pos = {f["properties"]["name"]: tuple(f["geometry"]["coordinates"][:2]) for f in st}

    def stations_near(self, p: tuple[float, float]) -> tuple[list[str], float]:
        """Vùng bay khu vực: các trạm trong AREA_STATION_KM quanh trọng tâm vùng; không có thì trạm gần nhất.
        Trả (trạm, khoảng cách tới trạm gần nhất, km)."""
        from b1 import geo
        d = {s: geo.distance_m(p, xy) / 1000.0 for s, xy in self.station_pos.items()}
        if not d:
            return [], float("inf")
        near = sorted(s for s, km in d.items() if km <= AREA_STATION_KM)
        return near or [min(d, key=d.get)], min(d.values())

    def stations_for(self, km_start: float, km_end: float) -> list[str]:
        lo, hi = min(km_start, km_end) - STATION_MARGIN_KM, max(km_start, km_end) + STATION_MARGIN_KM
        ids = [s for s, km in self.station_km.items() if lo <= km <= hi]
        if ids:
            return sorted(ids)
        mid = (km_start + km_end) / 2
        return [min(self.station_km, key=lambda s: abs(self.station_km[s] - mid))] if self.station_km else []

    def assess(self, block_ids: list[str], start: dt.datetime, end: dt.datetime, *, uas_id: str | None = None,
               now: dt.datetime | None = None) -> dict:
        now = now or dt.datetime.now(dt.timezone.utc)
        own = self.registry.weather_limits_for_uas(uas_id) if uas_id else None
        limits, defaulted = effective_limits(own)
        blocks = {b["id"]: b for b in self.airspace.block_layers()}
        segments = []
        for bid in block_ids:
            b = blocks.get(bid)
            if b is None:
                segments.append({"block_id": bid, "decision": "caution", "params": [], "why": "không có khối"})
                continue
            far_km = None
            if b.get("kind") == "area" and b.get("centroid"):
                stations, far_km = self.stations_near(tuple(b["centroid"]))
            else:
                stations = self.stations_for(b["km_start"], b["km_end"])
            layer = (b["floor_m"] + b["ceiling_m"]) / 2
            # Đang trong khung giờ bay (hoặc sắp bay trong 30 phút): xét số đo mới nhất; còn xa: xét dự báo cho khung giờ.
            use_obs = start - dt.timedelta(minutes=30) <= now <= end
            recs = self.surveillance.weather_records(stations, layer_agl_m=layer, start=start, end=end, now=now, observed=use_obs)
            decision, params = assess_records(recs, limits, now)
            if far_km is not None and far_km > AREA_STATION_KM and decision == "go":
                decision = "caution"  # trạm gần nhất ở xa vùng bay: số liệu không đại diện
                params = [*params, {"name": "station_distance_km", "value": round(far_km, 1), "limit": AREA_STATION_KM,
                                    "status": "caution", "why": "trạm quan trắc gần nhất ở xa vùng bay"}]
            segments.append({"block_id": bid, "km": None if far_km is not None else [b["km_start"], b["km_end"]], "stations": stations, "layer_agl_m": layer,
                             "basis": "observed" if use_obs else "forecast", "decision": decision, "params": params})
        decision = worst(*(s["decision"] for s in segments)) if segments else "caution"
        deciding = [f"{s['block_id']}: {p['name']} {p['value']} ({p['why']}, giới hạn {p['limit']})"
                    for s in segments for p in s["params"] if p["status"] == decision and decision != "go"]
        return {"decision": decision, "label": LABEL[decision], "deciding": deciding[:10], "segments": segments,
                "limits": limits, "limits_default_keys": defaulted, "uas_id": uas_id,
                "window": [start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds")],
                "assessed_at": now.isoformat(timespec="seconds")}
