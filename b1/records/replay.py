"""Phát lại một chuyến từ gói hồ sơ đã niêm phong (Mục 4.6: phát lại đọc đúng gói mà báo cáo đã dùng).

Đọc `telemetry.parquet`, `events.json`, `surveillance.json` trong ZIP (đã kiểm mã băm), lấy mẫu lại đều 10 Hz trên một
trục thời gian: số đo nội suy tuyến tính (hướng bay nội suy theo vòng tròn), chế độ, trạng thái giữ giá trị gần nhất trước đó.
Khung nằm trong khoảng trống > 2 giây giữa hai mẫu được đánh dấu `gap` để giao diện không vẽ như có dữ liệu thật.
Trả dạng cột cho nhẹ: 30 phút ở 10 Hz là 18.000 khung.
"""
from __future__ import annotations

import io
import json
import zipfile

import numpy as np

RATE_HZ = 10
SOURCE = {"stop_order": "lệnh dừng", "geofence": "rào địa lý", "mission": "nhiệm vụ", "manual": "cán bộ"}
GAP_S = 2.0


def _ms(t: str | None, t0: float) -> int | None:
    if not t:
        return None
    import datetime as dt
    return int(round((dt.datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp() - t0) * 1000))


def _r(a: np.ndarray, nd: int) -> list:
    return [None if np.isnan(v) else round(float(v), nd) for v in a]


def build(record: dict, data: bytes) -> dict:
    import pyarrow.parquet as pq
    z = zipfile.ZipFile(io.BytesIO(data))
    man = json.loads(z.read("manifest.json"))
    tab = pq.read_table(io.BytesIO(z.read("telemetry.parquet"))).to_pydict()
    events = json.loads(z.read("events.json"))
    surv = json.loads(z.read("surveillance.json"))
    fl = man["flight"]
    meta = {"record_id": record["id"], "version": record["version"], "sha256": record["sha256"], "flight_id": record["flight_id"],
            "request_ref": fl.get("request_ref"), "uas_id": fl.get("uas_id"), "block_ids": fl.get("block_ids"),
            "limitations": man["limitations"], "rate_hz": RATE_HZ, "samples": len(tab["t_source"])}
    if not tab["t_source"]:
        return {**meta, "t0": None, "n": 0, "series": {}, "dict": {}, "events": [], "weather": [], "rid": []}
    ts = np.array([t.timestamp() for t in tab["t_source"]])
    order = np.argsort(ts, kind="stable")
    ts = ts[order]
    t0, t1 = float(ts[0]), float(ts[-1])
    # nhãn thời gian lưu tới mili giây: đếm khung theo số nguyên mili giây, tránh hụt một khung do sai số số thực
    grid = t0 + np.arange(int(round((t1 - t0) * 1000)) // (1000 // RATE_HZ) + 1) / RATE_HZ

    def num(col):
        v = np.array([np.nan if x is None else x for x in tab[col]], dtype=float)[order]
        ok = ~np.isnan(v)
        if ok.sum() == 0:
            return np.full(grid.shape, np.nan)
        return np.interp(grid, ts[ok], v[ok])

    idx = np.clip(np.searchsorted(ts, grid, side="right") - 1, 0, len(ts) - 1)

    def cat(col):
        vals = [tab[col][i] for i in order]
        names = sorted({str(v) for v in vals})
        code = np.array([names.index(str(v)) for v in vals])
        return names, code[idx].tolist()

    trk = np.radians(np.array([x or 0.0 for x in tab["track"]], dtype=float)[order])
    track = (np.degrees(np.arctan2(np.interp(grid, ts, np.sin(trk)), np.interp(grid, ts, np.cos(trk)))) + 360) % 360
    nxt = np.clip(idx + 1, 0, len(ts) - 1)
    gap = ((ts[nxt] - ts[idx]) > GAP_S) & (grid > ts[idx] + 1.0 / RATE_HZ)
    modes, mode = cat("mode")
    c2n, c2 = cat("c2_state")
    armed = np.array([bool(x) for x in tab["armed"]])[order][idx]
    series = {"lat": _r(num("lat"), 7), "lon": _r(num("lon"), 7), "alt_agl": _r(num("alt_agl"), 1), "alt_amsl": _r(num("alt_amsl"), 1),
              "gs": _r(num("ground_speed"), 2), "vs": _r(num("vertical_speed"), 2), "track": _r(track, 1),
              "battery": _r(num("battery_pct"), 1), "c2_rssi": _r(num("c2_rssi_dbm"), 1), "c2_quality": _r(num("c2_quality_pct"), 1),
              "hdop": _r(num("hdop"), 2), "mode": mode, "c2_state": c2, "armed": armed.astype(int).tolist(),
              "gap": gap.astype(int).tolist()}
    ev = []
    for a in events.get("alerts", []):
        ev.append({"t_ms": _ms(a.get("t_source") or a["raised_at"], t0), "kind": "alert", "code": a["kind"], "severity": a["severity"],
                   "label": a["message"]})
    for c in events.get("commands", []):
        for k, lab in (("issued_at", "lập"), ("acked_at", f"xác nhận qua {c.get('ack_channel')}"), ("executing_at", "bắt đầu thi hành"),
                       ("completed_at", "thi hành xong")):
            if c.get(k):
                ev.append({"t_ms": _ms(c[k], t0), "kind": "command", "code": c["kind"], "severity": "warning",
                           "label": f"Lệnh {c['kind']} ({SOURCE.get(c['source'], c['source'])}): {lab}"})
    for x in events.get("stop_orders", []):
        ev.append({"t_ms": _ms(x["issued_at"], t0), "kind": "stop", "code": f"L{x['level']}", "severity": "critical",
                   "label": f"Lệnh dừng {x['ref']}: {x['level_text']}, {x['action_text']}"})
    for x in events.get("incidents", []):
        ev.append({"t_ms": _ms(x["started_at"], t0), "kind": "incident", "code": x["kind"], "severity": x["severity"],
                   "label": f"Sự cố {x['ref']}: {x['title']}"})
    ev = sorted([e for e in ev if e["t_ms"] is not None], key=lambda e: e["t_ms"])
    weather = [{"t_ms": _ms(w["t_station"], t0), "station_id": w["station_id"], "data": w["data"]} for w in surv.get("weather", [])]
    rid = [{"t_ms": _ms(r["t_station"], t0), "station_id": r["station_id"], "lat": (r["data"].get("position") or {}).get("lat"),
            "lon": (r["data"].get("position") or {}).get("lon")} for r in surv.get("rid", [])]
    import datetime as dt
    return {**meta, "t0": dt.datetime.fromtimestamp(t0, dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "duration_s": round(t1 - t0, 3), "n": len(grid), "series": series, "dict": {"mode": modes, "c2_state": c2n},
            "events": ev, "weather": weather, "rid": rid}
