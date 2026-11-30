"""Báo cáo kết quả bay thử (Mục 4.6, F-10): nội dung tính từ đúng một gói hồ sơ niêm phong.

Đặc tả nêu "11 nhóm nội dung" nhưng chưa liệt kê; danh sách dưới đây là đề xuất của B1 (giả định, chờ duyệt):

1. Thông tin chung          2. Mục tiêu và phạm vi       3. Vùng trời và cho phép cất cánh
4. Diễn biến chuyến bay     5. Bám tuyến và vùng bay     6. Đường truyền điều khiển
7. Năng lượng, tình trạng   8. Chất lượng dữ liệu        9. Nhận dạng và giám sát
10. Sự kiện, cảnh báo, lệnh, sự cố                       11. Giới hạn phép đo và kết luận

Nhóm 2 và phần kết luận của nhóm 11 do kỹ thuật viên bay thử, Trưởng bộ phận viết; mọi nhóm có ô ghi chú. Phần số liệu do B1
tính, không sửa được trên báo cáo. Tuyên bố giới hạn phép đo bắt buộc (đồng bộ thời gian, sai số GNSS, hành lang không radar).
"""
from __future__ import annotations

import datetime as dt
import io
import json
import math
import zipfile

import numpy as np

GROUPS = [
    ("general", "Thông tin chung"), ("objectives", "Mục tiêu và phạm vi bay thử"), ("airspace", "Vùng trời và cho phép cất cánh"),
    ("flight", "Diễn biến chuyến bay"), ("conformance", "Bám tuyến và vùng bay"), ("c2", "Đường truyền điều khiển"),
    ("energy", "Năng lượng và tình trạng phương tiện"), ("data_quality", "Chất lượng dữ liệu telemetry"),
    ("surveillance", "Nhận dạng và giám sát"), ("events", "Sự kiện, cảnh báo, lệnh, sự cố"),
    ("limitations", "Giới hạn phép đo và kết luận"),
]
EDITABLE = ("objectives", "conclusion")  # văn bản do người viết; mọi nhóm có thêm ghi chú (notes)


def _r(x, nd=1):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(float(x), nd)


def _pct(a: np.ndarray, q: float):
    a = a[~np.isnan(a)]
    return _r(np.percentile(a, q)) if a.size else None


def _dist_m(lat: np.ndarray, lon: np.ndarray) -> float:
    if lat.size < 2:
        return 0.0
    la, lo = np.radians(lat), np.radians(lon)
    dla, dlo = np.diff(la), np.diff(lo)
    h = np.sin(dla / 2) ** 2 + np.cos(la[:-1]) * np.cos(la[1:]) * np.sin(dlo / 2) ** 2
    return float(np.sum(2 * 6_371_000 * np.arcsin(np.sqrt(h))))


def compute(record: dict, data: bytes, *, centerline=None, normal_m: float = 500.0, contingency_m: float = 750.0) -> dict:
    """Số liệu 11 nhóm từ gói. `centerline` có project((lon, lat)) -> (lệch m, dọc tuyến m)."""
    import pyarrow.parquet as pq
    z = zipfile.ZipFile(io.BytesIO(data))
    man = json.loads(z.read("manifest.json"))
    fl = json.loads(z.read("flight.json"))
    ev = json.loads(z.read("events.json"))
    sv = json.loads(z.read("surveillance.json"))
    t = pq.read_table(io.BytesIO(z.read("telemetry.parquet"))).to_pydict()
    f, clr = fl["flight"], fl.get("clearance")
    n = len(t["t_source"])
    col = lambda k: np.array([np.nan if v is None else v for v in t[k]], dtype=float)  # noqa: E731
    ts = np.array([x.timestamp() for x in t["t_source"]]) if n else np.array([])
    tr = np.array([x.timestamp() for x in t["t_receive"]]) if n else np.array([])
    armed = np.array(t["armed"], dtype=bool) if n else np.array([], dtype=bool)
    iso = lambda s: dt.datetime.fromtimestamp(s, dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")  # noqa: E731

    g: dict[str, dict] = {}
    g["general"] = {"request_ref": f.get("request_ref"), "flight_id": f["id"], "uas_id": f.get("uas_id"),
                    "customer_id": f.get("customer_id"), "bvlos": f.get("bvlos"), "state": f.get("state"),
                    "scheduled": {"starts_at": f.get("starts_at"), "ends_at": f.get("ends_at")},
                    "record": {"id": record["id"], "version": record["version"], "sha256": record["sha256"]}}
    g["objectives"] = {}
    g["airspace"] = {"block_ids": f.get("block_ids") or [],
                     "clearance": clr and {"id": clr["id"], "sha256": clr["sha256"], "signed_at": clr["signed_at"],
                                           "revoked_at": clr.get("revoked_at"), "revoked_reason": clr.get("revoked_reason")}}
    if n:
        on = np.where(armed)[0]
        t_off = ts[on[0]] if on.size else None
        t_land = None
        if on.size:
            after = np.where(~armed[on[-1]:])[0]
            t_land = ts[on[-1] + after[0]] if after.size else None
        lat, lon, agl, amsl, gs, vs = col("lat"), col("lon"), col("alt_agl"), col("alt_amsl"), col("ground_speed"), col("vertical_speed")
        air = armed
        g["flight"] = {"first_sample": iso(ts[0]), "last_sample": iso(ts[-1]), "takeoff": t_off and iso(t_off),
                       "landing": t_land and iso(t_land),
                       "airborne_s": _r(t_land - t_off) if t_off and t_land else (_r(ts[-1] - t_off) if t_off else None),
                       "distance_km": _r(_dist_m(lat[air], lon[air]) / 1000, 2) if air.any() else 0.0,
                       "max_alt_agl_m": _r(np.nanmax(agl)) if not np.isnan(agl).all() else None,
                       "max_alt_amsl_m": _r(np.nanmax(amsl)) if not np.isnan(amsl).all() else None,
                       "max_ground_speed_ms": _r(np.nanmax(gs), 2), "p95_ground_speed_ms": _pct(gs, 95),
                       "max_climb_ms": _r(np.nanmax(vs), 2), "max_descent_ms": _r(-np.nanmin(vs), 2),
                       "modes": sorted(set(t["mode"]))}
        if centerline is not None and air.any():
            proj = np.array([centerline.project((lo_, la_)) for la_, lo_ in zip(lat[air], lon[air])])
            lat_m, km = proj[:, 0], proj[:, 1] / 1000
            g["conformance"] = {"max_lateral_m": _r(lat_m.max()), "p95_lateral_m": _r(np.percentile(lat_m, 95)),
                                "share_in_normal_pct": _r(100 * np.mean(lat_m <= normal_m)),
                                "share_in_contingency_pct": _r(100 * np.mean((lat_m > normal_m) & (lat_m <= contingency_m))),
                                "share_outside_pct": _r(100 * np.mean(lat_m > contingency_m)),
                                "km_range": [_r(km.min(), 2), _r(km.max(), 2)], "normal_half_width_m": normal_m,
                                "contingency_half_width_m": contingency_m}
        else:
            g["conformance"] = {}
        q, rssi = col("c2_quality_pct"), col("c2_rssi_dbm")
        dts = np.diff(ts, append=ts[-1])
        st = np.array(t["c2_state"])
        g["c2"] = {"quality_min_pct": _r(np.nanmin(q)) if not np.isnan(q).all() else None, "quality_p50_pct": _pct(q, 50),
                   "rssi_min_dbm": _r(np.nanmin(rssi)) if not np.isnan(rssi).all() else None, "rssi_p50_dbm": _pct(rssi, 50),
                   "degraded_s": _r(float(np.sum(dts[st == "degraded"]))), "lost_s": _r(float(np.sum(dts[st == "lost"]))),
                   "lost_events": int(np.sum((st[1:] == "lost") & (st[:-1] != "lost"))) + int(st[0] == "lost")}
        bat = col("battery_pct")
        flags = sorted({x for s in t["safety_flags"] if s for x in s.split(",") if x})
        g["energy"] = {"battery_start_pct": _r(bat[~np.isnan(bat)][0]) if (~np.isnan(bat)).any() else None,
                       "battery_end_pct": _r(bat[~np.isnan(bat)][-1]) if (~np.isnan(bat)).any() else None,
                       "battery_min_pct": _r(np.nanmin(bat)) if (~np.isnan(bat)).any() else None, "safety_flags": flags}
        gaps = np.diff(ts)
        lat_ms = (tr - ts) * 1000
        live = ~np.array(t["backfill"], dtype=bool)
        span = ts[-1] - ts[0]
        g["data_quality"] = {"samples": n, "rate_hz": _r(n / span, 2) if span > 0 else None,
                             "gaps_over_2s": int(np.sum(gaps > 2.0)), "longest_gap_s": _r(gaps.max(), 2) if gaps.size else 0.0,
                             "backfill_pct": _r(100 * (1 - live.mean())),
                             "receive_latency_p50_ms": _pct(lat_ms[live], 50) if live.any() else None,
                             "receive_latency_p95_ms": _pct(lat_ms[live], 95) if live.any() else None,
                             "hdop_p95": _pct(col("hdop"), 95), "satellites_min": int(np.nanmin(col("satellites")))}
    else:
        g["flight"] = g["conformance"] = g["c2"] = g["energy"] = {}
        g["data_quality"] = {"samples": 0}
    rec = sv.get("reconciliation") or {}
    g["surveillance"] = {"rid_messages": len(sv.get("rid", [])), "rid_stations": sorted({r["station_id"] for r in sv.get("rid", [])}),
                         "reconciliation": rec, "weather_records": len(sv.get("weather", []))}
    al = ev.get("alerts", [])
    g["events"] = {"alerts": len(al), "alerts_by_kind": {k: sum(1 for a in al if a["kind"] == k) for k in sorted({a["kind"] for a in al})},
                   "critical_alerts": sum(1 for a in al if a["severity"] == "critical"),
                   "commands": [{"id": c["id"], "kind": c["kind"], "source": c["source"], "state": c["state"], "ack_channel": c["ack_channel"],
                                 "latency_s": c["latency_s"]} for c in ev.get("commands", [])],
                   "stop_orders": [{"ref": x["ref"], "level": x["level"], "action": x["action"], "issued_at": x["issued_at"]}
                                   for x in ev.get("stop_orders", [])],
                   "incidents": [{"ref": x["ref"], "title": x["title"], "state": x["state"]} for x in ev.get("incidents", [])]}
    g["limitations"] = {"statements": man["limitations"], "not_included": man.get("not_included", [])}
    return g


def pdf(report: dict) -> bytes:
    """PDF của báo cáo đã ký: 11 nhóm, ghi chú, người ký, mã băm gói. Chưa đạt PDF/A-3."""
    from xml.sax.saxutils import escape

    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    from b1.records.pack import _font
    font = _font()
    st = getSampleStyleSheet()
    for k in ("Title", "Heading2", "BodyText"):
        st[k].fontName = font
    small = st["BodyText"].clone("small", fontSize=8, leading=10)
    buf = io.BytesIO()
    c = report["content"]
    ref = c["general"]["request_ref"] or report["flight_id"]
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
                            title=f"Báo cáo kết quả bay thử {ref}", author="B1", creator="B1", producer="B1", invariant=1)
    body = [Paragraph(f"Báo cáo kết quả bay thử {escape(str(ref))} – phiên bản {report['version']}", st["Title"]),
            Paragraph(f"Dựa trên gói hồ sơ phiên bản {c['general']['record']['version']}, SHA-256 {c['general']['record']['sha256']}.", small)]

    order = {k: i for i, k in enumerate(LABELS)}

    def kv(d: dict, depth: int = 0) -> list:
        out = []
        for k, v in sorted(d.items(), key=lambda kv_: order.get(kv_[0], 999)):  # JSONB không giữ thứ tự khoá
            if isinstance(v, dict) and v:
                out.append(Paragraph("&nbsp;" * 4 * depth + f"<b>{escape(LABELS.get(k, k))}</b>", st["BodyText"]))
                out += kv(v, depth + 1)
            elif isinstance(v, list) and v and isinstance(v[0], dict):
                out.append(Paragraph("&nbsp;" * 4 * depth + f"<b>{escape(LABELS.get(k, k))}</b>: {len(v)}", st["BodyText"]))
                out += [Paragraph("&nbsp;" * 4 * (depth + 1) + "• " + escape(", ".join(f"{a}: {b}" for a, b in x.items() if b is not None)),
                                  small) for x in v]
            else:
                val = (("không có" if not v else ", ".join(map(str, v))) if isinstance(v, list) else "có" if v is True else "không" if v is False
                       else "—" if v is None or v == {} else str(v))
                out.append(Paragraph("&nbsp;" * 4 * depth + f"{escape(LABELS.get(k, k))}: {escape(val)}", st["BodyText"]))
        return out

    for i, (key, title) in enumerate(GROUPS, 1):
        body += [Spacer(1, 3 * mm), Paragraph(f"{i}. {title}", st["Heading2"])]
        if key == "objectives":
            body.append(Paragraph(escape(report["text"].get("objectives") or "—"), st["BodyText"]))
        elif key == "limitations":
            body += [Paragraph("• " + escape(x), st["BodyText"]) for x in c["limitations"]["statements"]]
            body += [Paragraph("Chưa có trong hồ sơ: " + escape("; ".join(c["limitations"]["not_included"])), small)]
            body.append(Paragraph("<b>Kết luận:</b> " + escape(report["text"].get("conclusion") or "—"), st["BodyText"]))
        else:
            body += kv(c.get(key) or {}) or [Paragraph("Không có dữ liệu.", st["BodyText"])]
        note = (report["text"].get("notes") or {}).get(key)
        if note:
            body.append(Paragraph("<i>Ghi chú:</i> " + escape(note), st["BodyText"]))
    body += [Spacer(1, 6 * mm), Paragraph(f"Lập nháp: {report['draft_at']} (B1). Ký: {escape(report.get('signed_by_label') or '')} lúc "
                                          f"{report.get('signed_at')}; hạn ký {report['due_at']}.", small),
             Paragraph("Chữ ký của hệ thống B1 gắn với người ký qua danh tính đã xác thực đa yếu tố; chưa phải chữ ký số theo Luật "
                       "Giao dịch điện tử.", small)]
    doc.build(body)
    return buf.getvalue()


LABELS = {
    "request_ref": "Số yêu cầu", "flight_id": "Mã chuyến", "uas_id": "UAS ID", "customer_id": "Mã khách hàng", "bvlos": "Ngoài tầm nhìn",
    "state": "Trạng thái", "scheduled": "Khung giờ đã xếp", "starts_at": "Bắt đầu", "ends_at": "Kết thúc", "record": "Gói hồ sơ",
    "id": "Mã", "version": "Phiên bản", "sha256": "SHA-256", "block_ids": "Khối", "clearance": "Cho phép cất cánh",
    "signed_at": "Ký lúc", "revoked_at": "Rút lúc", "revoked_reason": "Lý do rút", "first_sample": "Mẫu đầu", "last_sample": "Mẫu cuối",
    "takeoff": "Cất cánh", "landing": "Hạ cánh", "airborne_s": "Thời gian bay (s)", "distance_km": "Quãng đường (km)",
    "max_alt_agl_m": "Cao nhất so mặt đất (m)", "max_alt_amsl_m": "Cao nhất so mực nước biển (m)",
    "max_ground_speed_ms": "Tốc độ ngang lớn nhất (m/s)", "p95_ground_speed_ms": "Tốc độ ngang p95 (m/s)",
    "max_climb_ms": "Lên nhanh nhất (m/s)", "max_descent_ms": "Xuống nhanh nhất (m/s)", "modes": "Chế độ bay",
    "max_lateral_m": "Lệch tim tuyến lớn nhất (m)", "p95_lateral_m": "Lệch tim tuyến p95 (m)",
    "share_in_normal_pct": "Thời gian trong vùng bình thường (%)", "share_in_contingency_pct": "Trong vùng dự phòng (%)",
    "share_outside_pct": "Ngoài vùng dự phòng (%)", "km_range": "Đoạn tuyến (Km)", "normal_half_width_m": "Nửa bề rộng vùng bình thường (m)",
    "contingency_half_width_m": "Nửa bề rộng vùng dự phòng (m)", "quality_min_pct": "Chất lượng thấp nhất (%)",
    "quality_p50_pct": "Chất lượng trung vị (%)", "rssi_min_dbm": "RSSI thấp nhất (dBm)", "rssi_p50_dbm": "RSSI trung vị (dBm)",
    "degraded_s": "Thời gian suy giảm (s)", "lost_s": "Thời gian mất (s)", "lost_events": "Số lần mất",
    "battery_start_pct": "Pin đầu (%)", "battery_end_pct": "Pin cuối (%)", "battery_min_pct": "Pin thấp nhất (%)",
    "safety_flags": "Cờ an toàn", "samples": "Số mẫu", "rate_hz": "Tần suất (Hz)", "gaps_over_2s": "Khoảng mất > 2 s",
    "longest_gap_s": "Khoảng mất dài nhất (s)", "backfill_pct": "Gửi bù (%)", "receive_latency_p50_ms": "Trễ nhận p50 (ms)",
    "receive_latency_p95_ms": "Trễ nhận p95 (ms)", "hdop_p95": "HDOP p95", "satellites_min": "Vệ tinh ít nhất",
    "rid_messages": "Bản tin Remote ID thu tại trạm", "rid_stations": "Trạm thu", "reconciliation": "Đối chiếu Remote ID",
    "weather_records": "Bản ghi thời tiết", "alerts": "Cảnh báo", "alerts_by_kind": "Theo loại", "critical_alerts": "Nguy cấp",
    "commands": "Lệnh tới phương tiện", "stop_orders": "Lệnh dừng", "incidents": "Sự cố",
    "kind": "Loại", "source": "Nguồn", "ack_channel": "Kênh xác nhận", "ref": "Số", "level": "Cấp", "action": "Hành động",
    "issued_at": "Lúc", "title": "Nội dung", "latency_s": "Độ trễ (s)",
}
