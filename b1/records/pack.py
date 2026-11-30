"""Đóng gói hồ sơ một chuyến bay thành tệp ZIP có danh mục và SHA-256 (Đặc tả Mục 4.6, F-10).

Hàm thuần: nhận dữ liệu đã gom, trả bytes của ZIP và danh mục. ZIP tất định (thứ tự tệp, giờ trong ZIP lấy theo giờ lập gói)
để cùng dữ liệu cho cùng mã băm.

Tệp trong gói:
- `manifest.json`: định dạng gói, chuyến, khoảng thời gian, danh sách tệp (đường dẫn, kiểu, số dòng, kích thước, SHA-256,
  nhóm dữ liệu theo Mục 7.2: personal | technical | security), nguồn dữ liệu và tuyên bố giới hạn phép đo.
- `flight.json`: chuyến, cho phép cất cánh, khách hàng (mã), khối.
- `telemetry.csv`, `telemetry.parquet`: mọi mẫu telemetry đã nhận của chuyến, đủ ba nhãn thời gian.
- `track.geojson`, `track.kml`: quỹ đạo và điểm sự kiện.
- `events.json`: cảnh báo, lệnh tới phương tiện, lệnh dừng, báo cáo sự cố liên quan.
- `surveillance.json`: Remote ID của UAS ID thu tại trạm, thời tiết và trạng thái trạm trong khoảng bay, kết quả đối chiếu.
- `audit.json`: nhật ký kiểm toán của chuyến và các lệnh liên quan.
- `summary.pdf`: trang tóm tắt và bảng mã băm (bản báo cáo kết quả bay thử đầy đủ ở bước sau).

Chưa có: video MP4/H.265 (chưa có nguồn camera); PDF chưa đạt PDF/A-3.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import json
import zipfile
from xml.sax.saxutils import escape

FORMAT = "b1.flight-record/0.1"

TEL_COLS = ["t_source", "t_receive", "t_ingest", "channel", "backfill", "lat", "lon", "alt_value", "alt_ref", "alt_agl", "alt_amsl",
            "ground_speed", "vertical_speed", "track", "fix_type", "satellites", "hdop", "battery_pct", "voltage", "fuel_pct", "mode",
            "autonomy", "armed", "safety_flags", "c2_state", "c2_rssi_dbm", "c2_quality_pct"]

LIMITATIONS = [
    "Đồng bộ thời gian: nhãn thời gian tại nguồn do trạm điều khiển của khách gắn; B1 chưa kiểm được độ chính xác đồng hồ "
    "của khách (NTP/PTP chưa chốt, D6). Nhãn nhận và ghi theo đồng hồ máy chủ B1.",
    "Vị trí: theo GNSS của phương tiện (sai số theo HDOP và số vệ tinh trong từng mẫu); B1 không đo độc lập vị trí phương tiện.",
    "Hành lang không có radar: phương tiện không phát telemetry, Remote ID hoặc ADS-B thì không có trong hồ sơ.",
    "Độ cao so với mặt đất, mực nước biển suy từ hằng số địa hình, geoid tạm của bản sao số khi phương tiện không gửi.",
]


def _json(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, indent=1, default=str, sort_keys=False).encode()


def _iso(t) -> str | None:
    if t is None:
        return None
    if isinstance(t, str):
        return t
    return t.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def telemetry_rows(samples: list) -> list[dict]:
    rows = []
    for x in samples:
        r = {c: getattr(x, c) for c in TEL_COLS}
        for c in ("t_source", "t_receive", "t_ingest"):
            r[c] = _iso(r[c])
        r["safety_flags"] = ",".join(r["safety_flags"] or [])
        rows.append(r)
    return rows


def _csv(rows: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=TEL_COLS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode()


def _parquet(rows: list[dict]) -> bytes:
    import pyarrow as pa
    import pyarrow.parquet as pq
    types = {"backfill": pa.bool_(), "armed": pa.bool_(), "satellites": pa.int32()}
    for c in ("lat", "lon", "alt_value", "alt_agl", "alt_amsl", "ground_speed", "vertical_speed", "track", "hdop", "battery_pct",
              "voltage", "fuel_pct", "c2_rssi_dbm", "c2_quality_pct"):
        types[c] = pa.float64()
    schema = pa.schema([(c, types.get(c, pa.string())) for c in TEL_COLS])
    cols = {c: [r[c] for r in rows] for c in TEL_COLS}
    for c in ("t_source", "t_receive", "t_ingest"):
        cols[c] = [dt.datetime.fromisoformat(v.replace("Z", "+00:00")) if v else None for v in cols[c]]
    schema = schema.set(schema.get_field_index("t_source"), pa.field("t_source", pa.timestamp("ms", tz="UTC")))
    schema = schema.set(schema.get_field_index("t_receive"), pa.field("t_receive", pa.timestamp("ms", tz="UTC")))
    schema = schema.set(schema.get_field_index("t_ingest"), pa.field("t_ingest", pa.timestamp("ms", tz="UTC")))
    table = pa.table(cols, schema=schema)
    buf = io.BytesIO()
    pq.write_table(table, buf, compression="zstd")
    return buf.getvalue()


def _point_at(rows: list[dict], t: str | None) -> dict | None:
    """Mẫu gần nhất trước thời điểm t (chuỗi ISO, so được theo thứ tự chữ)."""
    if not t or not rows:
        return None
    best = None
    for r in rows:
        if r["t_source"] <= t:
            best = r
        else:
            break
    return best or rows[0]


def _geojson(flight: dict, rows: list[dict], marks: list[dict]) -> bytes:
    feats = []
    if rows:
        feats.append({"type": "Feature", "properties": {"kind": "track", "flight_id": str(flight["id"]), "uas_id": flight.get("uas_id"),
                                                        "alt": "alt_amsl (m, mực nước biển) nếu có, không thì alt_value",
                                                        "t_start": rows[0]["t_source"], "t_end": rows[-1]["t_source"]},
                      "geometry": {"type": "LineString",
                                   "coordinates": [[r["lon"], r["lat"], r["alt_amsl"] if r["alt_amsl"] is not None else r["alt_value"]]
                                                   for r in rows]}})
        for name, r in (("takeoff", rows[0]), ("last", rows[-1])):
            feats.append({"type": "Feature", "properties": {"kind": name, "t": r["t_source"]},
                          "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]}})
    for m in marks:
        r = _point_at(rows, m["t"])
        if r:
            feats.append({"type": "Feature", "properties": {"kind": m["kind"], "t": m["t"], "label": m["label"]},
                          "geometry": {"type": "Point", "coordinates": [r["lon"], r["lat"]]}})
    return _json({"type": "FeatureCollection", "features": feats})


def _kml(flight: dict, rows: list[dict], marks: list[dict]) -> bytes:
    amsl = rows and all(r["alt_amsl"] is not None for r in rows)
    coords = " ".join(f"{r['lon']:.7f},{r['lat']:.7f},{(r['alt_amsl'] if amsl else (r['alt_agl'] or 0.0)):.1f}" for r in rows)
    pm = []
    for m in marks:
        r = _point_at(rows, m["t"])
        if r:
            pm.append(f"<Placemark><name>{escape(m['label'])}</name><TimeStamp><when>{m['t']}</when></TimeStamp>"
                      f"<Point><coordinates>{r['lon']:.7f},{r['lat']:.7f}</coordinates></Point></Placemark>")
    name = escape(f"{flight.get('request_ref') or flight['id']} {flight.get('uas_id') or ''}")
    doc = (f'<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>{name}</name>'
           f'<Placemark><name>Quỹ đạo</name><LineString><altitudeMode>{"absolute" if amsl else "relativeToGround"}</altitudeMode>'
           f"<coordinates>{coords}</coordinates></LineString></Placemark>{''.join(pm)}</Document></kml>\n")
    return doc.encode()


def _font() -> str:
    """Phông có dấu tiếng Việt (DejaVu Sans); không có thì Helvetica (mất dấu)."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "DejaVu" in pdfmetrics.getRegisteredFontNames():
        return "DejaVu"
    for path in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf"):
        try:
            pdfmetrics.registerFont(TTFont("DejaVu", path))
            return "DejaVu"
        except Exception:  # noqa: BLE001
            continue
    return "Helvetica"


def _pdf(meta: dict, files: list[dict]) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    font = _font()
    st = getSampleStyleSheet()
    for k in ("Title", "Heading2", "BodyText"):
        st[k].fontName = font
    small = st["BodyText"].clone("small", fontSize=7, leading=9)
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
                            title=f"Hồ sơ chuyến bay {meta['flight']['request_ref']}", author="B1",
                            creator="B1", producer="B1", invariant=1)
    f = meta["flight"]
    body = [Paragraph(f"Hồ sơ chuyến bay {escape(str(f['request_ref']))} – phiên bản {meta['version']}", st["Title"]),
            Paragraph(f"UAS ID {escape(str(f['uas_id']))}; khối {', '.join(f['block_ids'])}; trạng thái {f['state']}.", st["BodyText"]),
            Paragraph(f"Khoảng dữ liệu: {meta['window']['start']} → {meta['window']['end']} (UTC); {meta['counts']['samples']} mẫu "
                      f"telemetry, {meta['counts']['alerts']} cảnh báo, {meta['counts']['commands']} lệnh tới phương tiện, "
                      f"{meta['counts']['stop_orders']} lệnh dừng, {meta['counts']['incidents']} báo cáo sự cố.", st["BodyText"]),
            Paragraph(f"Lập lúc {meta['generated_at']} bởi {escape(meta['generated_by'])}; lý do: {escape(meta['reason'])}.", st["BodyText"]),
            Spacer(1, 4 * mm), Paragraph("Giới hạn phép đo", st["Heading2"])]
    body += [Paragraph("• " + escape(x), st["BodyText"]) for x in meta["limitations"]]
    body += [Spacer(1, 4 * mm), Paragraph("Danh mục tệp (SHA-256)", st["Heading2"])]
    t = Table([["Tệp", "Nhóm", "Byte", "SHA-256"]] + [[x["path"], x["class"], str(x["bytes"]), Paragraph(x["sha256"], small)]
                                                         for x in files], colWidths=[40 * mm, 22 * mm, 20 * mm, 98 * mm])
    t.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), font), ("FONTSIZE", (0, 0), (-1, -1), 7),
                           ("GRID", (0, 0), (-1, -1), 0.3, "#999999"), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    body += [t, Spacer(1, 3 * mm), Paragraph("Mã băm của cả tệp ZIP và chữ ký của B1 lưu ở B1 (GET /v1/records/{id}); tệp "
                                             "manifest.json trong gói liệt kê mã băm của mọi tệp, kể cả tệp này.", small)]
    doc.build(body)
    return buf.getvalue()


def build(*, record_id: str, version: int, reason: str, generated_at: dt.datetime, generated_by: str, flight: dict,
          clearance: dict | None, samples: list, alerts: list[dict], commands: list[dict], stop_orders: list[dict],
          incidents: list[dict], surveillance: dict, audit: list[dict], sources: dict) -> tuple[bytes, dict]:
    rows = telemetry_rows(samples)
    window = {"start": rows[0]["t_source"] if rows else _iso(flight.get("starts_at")),
              "end": rows[-1]["t_source"] if rows else _iso(flight.get("ends_at"))}
    marks = ([{"kind": "alert", "t": a.get("t_source") or a["raised_at"], "label": f"{a['kind']}: {a['message']}"} for a in alerts]
             + [{"kind": "command", "t": c["issued_at"], "label": f"Lệnh {c['kind']} ({c['source']})"} for c in commands])
    marks.sort(key=lambda m: m["t"] or "")
    fl = {**{k: (str(v) if k in ("id", "customer_id") and v else _iso(v) if isinstance(v, dt.datetime) else v)
             for k, v in flight.items()}}
    files: list[tuple[str, str, str, bytes, int | None, str]] = [
        ("flight.json", "application/json", "technical", _json({"flight": fl, "clearance": clearance}), None,
         "Chuyến bay, cho phép cất cánh"),
        ("telemetry.csv", "text/csv", "technical", _csv(rows), len(rows), "Mẫu telemetry, ba nhãn thời gian"),
        ("telemetry.parquet", "application/vnd.apache.parquet", "technical", _parquet(rows), len(rows), "Như telemetry.csv"),
        ("track.geojson", "application/geo+json", "technical", _geojson(flight, rows, marks), None, "Quỹ đạo, điểm sự kiện"),
        ("track.kml", "application/vnd.google-earth.kml+xml", "technical", _kml(flight, rows, marks), None, "Quỹ đạo, điểm sự kiện"),
        ("events.json", "application/json", "security",
         _json({"alerts": alerts, "commands": commands, "stop_orders": stop_orders, "incidents": incidents}),
         len(alerts) + len(commands) + len(stop_orders) + len(incidents), "Cảnh báo, lệnh, lệnh dừng, sự cố"),
        ("surveillance.json", "application/json", "technical", _json(surveillance),
         sum(len(v) for v in surveillance.values() if isinstance(v, list)), "Remote ID, thời tiết, trạng thái trạm, đối chiếu"),
        ("audit.json", "application/json", "personal", _json(audit), len(audit), "Nhật ký kiểm toán (có người thao tác)"),
    ]
    entries = [{"path": p, "media_type": m, "class": c, "rows": n, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest(),
                "description": d} for p, m, c, b, n, d in files]
    meta = {"format": FORMAT, "record_id": record_id, "version": version, "reason": reason, "generated_at": _iso(generated_at),
            "generated_by": generated_by, "flight": fl, "window": window,
            "counts": {"samples": len(rows), "alerts": len(alerts), "commands": len(commands), "stop_orders": len(stop_orders),
                       "incidents": len(incidents), "audit": len(audit)},
            "limitations": LIMITATIONS, "sources": sources,
            "not_included": ["Video MP4/H.265: chưa có nguồn camera trạm", "PDF chưa đạt PDF/A-3"]}
    pdf = _pdf(meta, entries)
    files.append(("summary.pdf", "application/pdf", "technical", pdf, None, "Trang tóm tắt, bảng mã băm"))
    entries.append({"path": "summary.pdf", "media_type": "application/pdf", "class": "technical", "rows": None, "bytes": len(pdf),
                    "sha256": hashlib.sha256(pdf).hexdigest(), "description": "Trang tóm tắt, bảng mã băm"})
    manifest = {**meta, "files": entries}
    mbytes = _json(manifest)
    stamp = generated_at.astimezone(dt.timezone.utc).timetuple()[:6]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for path, data in [("manifest.json", mbytes)] + [(p, b) for p, _, _, b, _, _ in files]:
            zi = zipfile.ZipInfo(path, date_time=stamp)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o444 << 16
            z.writestr(zi, data)
    return buf.getvalue(), manifest


def verify_zip(data: bytes) -> dict:
    """Kiểm từng tệp trong ZIP theo manifest.json. Trả {ok, files: [{path, ok}], extra, missing}."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        man = json.loads(z.read("manifest.json"))
        names = set(z.namelist()) - {"manifest.json"}
        res = []
        for e in man["files"]:
            ok = e["path"] in names and hashlib.sha256(z.read(e["path"])).hexdigest() == e["sha256"]
            res.append({"path": e["path"], "ok": ok})
        listed = {e["path"] for e in man["files"]}
    return {"ok": all(r["ok"] for r in res) and names == listed, "files": res, "extra": sorted(names - listed),
            "missing": sorted(listed - names)}
