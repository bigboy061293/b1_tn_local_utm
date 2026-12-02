"""Dữ liệu chỉ đọc cho tỉnh và cơ quan quản lý (I-03, Mục 6 "API chỉ đọc ... có từ bản 1"): vị trí, vận tốc, quỹ đạo dự kiến,
trạng thái khối, danh sách chuyến đã xếp lịch.

- Vị trí, vận tốc: mẫu telemetry mới nhất của chuyến đang bay (tuổi dữ liệu `age_s`); độ cao luôn kèm hệ quy chiếu.
- Quỹ đạo dự kiến: khung giờ, các khối được phép (ranh, tầng độ cao kèm hệ quy chiếu) và điểm dự đoán 10/30/60 giây theo hướng,
  tốc độ hiện tại (ngoại suy tuyến tính, không phải kế hoạch bay của khách). Kế hoạch theo điểm của khách chưa có trong hợp đồng.
- Không có dữ liệu cá nhân: không tên người điều khiển, không vị trí người điều khiển; khách hàng chỉ ghi mã.
- Chỉ đọc qua API Python của dịch vụ giám sát, vùng trời, vận hành (AT-13).
"""
from __future__ import annotations

import datetime as dt
import math

ACTIVE = ("cleared", "airborne")
LISTED = ("scheduled", "cleared", "airborne", "landed")


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def project(lat: float, lon: float, gs: float | None, track: float | None, secs: tuple[int, ...] = (10, 30, 60)) -> list[dict]:
    if gs is None or track is None or gs < 0.5:
        return []
    out = []
    for t in secs:
        d = gs * t
        out.append({"t_plus_s": t, "lat": round(lat + d * math.cos(math.radians(track)) / 111_320.0, 7),
                    "lon": round(lon + d * math.sin(math.radians(track)) / (111_320.0 * math.cos(math.radians(lat))), 7)})
    return out


class OversightService:
    def __init__(self, *, monitor, airspace, operations):
        self.monitor, self.airspace, self.operations = monitor, airspace, operations

    def blocks(self, now: dt.datetime | None = None) -> list[dict]:
        out = []
        for b in self.airspace.state(now):
            a = b["active_activation"]
            out.append({"id": b["id"], "name": b["name"], "status": b["status"], "geometry": b["geometry"],
                        "km": [b["km_start"], b["km_end"]],
                        "floor": {"value": b["floor_m"], "reference": b["floor_ref"]},
                        "ceiling": {"value": b["ceiling_m"], "reference": b["ceiling_ref"]},
                        "active": {k: a.get(k) for k in ("id", "starts_at", "ends_at", "floor_m", "floor_ref", "ceiling_m",
                                                         "ceiling_ref")} if a else None,
                        "upcoming": [{k: x.get(k) for k in ("id", "state", "starts_at", "ends_at")} for x in b["upcoming"]],
                        "data_status": b["data_status"]})
        return out

    def flights(self, start: dt.datetime, end: dt.datetime, states: tuple[str, ...] = LISTED) -> list[dict]:
        return [{"flight_id": f["flight_id"], "request_ref": f["queue_no"], "uas_id": f["uas_id"], "customer_id": f["customer_id"],
                 "state": f["state"], "starts_at": f["starts_at"], "ends_at": f["ends_at"], "block_ids": f["block_ids"],
                 "bvlos": f["bvlos"]} for f in self.operations.flights_between(start, end, states)]

    def snapshot(self, now: dt.datetime | None = None) -> dict:
        now = now or dt.datetime.now(dt.timezone.utc)
        blocks = self.blocks(now)
        bmap = {b["id"]: b for b in blocks}
        live = {x["flight_id"]: x for x in self.monitor.live_flights()}
        flights = []
        for f in self.operations.in_states(ACTIVE):
            fid = str(f["id"])
            x = live.get(fid)
            pos = vel = None
            if x and x.get("lat") is not None:
                alt = ({"value": x["alt_amsl"], "reference": "AMSL"} if x.get("alt_amsl") is not None
                       else {"value": x.get("alt_agl"), "reference": "AGL"})
                pos = {"lat": x["lat"], "lon": x["lon"], "altitude": alt, "alt_agl": x.get("alt_agl"), "t_source": x["t_source"],
                       "t_receive": x["t_receive"], "age_s": x["age_s"], "km": x.get("km"), "lateral_m": x.get("lateral_m")}
                vel = {"ground_speed": x.get("ground_speed"), "track": x.get("track"), "vertical_speed": x.get("vertical_speed")}
            flights.append({
                "flight_id": fid, "request_ref": f["request_ref"], "uas_id": f["uas_id"], "customer_id": str(f["customer_id"]),
                "state": (x or {}).get("state") or f["state"], "conformance": (x or {}).get("conformance"), "position": pos,
                "velocity": vel,
                "intent": {"starts_at": _iso(f["starts_at"]), "ends_at": _iso(f["ends_at"]),
                           "volumes": [{"block_id": b, "floor": bmap[b]["floor"], "ceiling": bmap[b]["ceiling"]}
                                       for b in f["block_ids"] if b in bmap],
                           "projection": project(pos["lat"], pos["lon"], vel["ground_speed"], vel["track"]) if pos else [],
                           "projection_method": "ngoại suy tuyến tính theo hướng, tốc độ hiện tại"}})
        return {"generated_at": _iso(now), "flights": flights, "blocks": blocks}

    def geojson(self, now: dt.datetime | None = None) -> dict:
        snap = self.snapshot(now)
        feats = [{"type": "Feature", "id": f"block:{b['id']}", "geometry": b["geometry"],
                  "properties": {"kind": "block", **{k: v for k, v in b.items() if k != "geometry"}}} for b in snap["blocks"]]
        for f in snap["flights"]:
            if f["position"]:
                p = f["position"]
                feats.append({"type": "Feature", "id": f"flight:{f['flight_id']}",
                              "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"], p["altitude"]["value"]]},
                              "properties": {"kind": "flight", **{k: v for k, v in f.items() if k not in ("position", "intent")},
                                             "altitude": p["altitude"], "t_source": p["t_source"], "age_s": p["age_s"]}})
                if f["intent"]["projection"]:
                    feats.append({"type": "Feature", "id": f"projection:{f['flight_id']}",
                                  "geometry": {"type": "LineString", "coordinates": [[p["lon"], p["lat"]]] + [
                                      [q["lon"], q["lat"]] for q in f["intent"]["projection"]]},
                                  "properties": {"kind": "projection", "flight_id": f["flight_id"], "seconds": 60}})
        return {"type": "FeatureCollection", "generated_at": snap["generated_at"], "features": feats}
