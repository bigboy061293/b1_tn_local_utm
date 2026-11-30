"""Trích xuất gói hồ sơ cho một mục đích (F-11 "trích xuất có kiểm soát quyền", Mục 7.2).

Gói gốc niêm phong không đổi. Bản trích xuất là ZIP dẫn xuất:
- `manifest.json` định dạng `b1.flight-record-export/0.1`: mã lần trích xuất, mục đích, hồ sơ (`full` | `redacted`), người
  trích xuất, `derived_from` (mã gói, phiên bản, SHA-256 và chữ ký của gói gốc), cách làm mờ, danh mục tệp với SHA-256 mới.
- Tệp JSON qua `Redactor` khi hồ sơ là `redacted`; telemetry, quỹ đạo giữ nguyên (không có trường cá nhân).
- `summary.pdf` dựng lại từ danh mục đã làm mờ (bản gốc có tên người lập gói).

Người nhận đối chiếu: SHA-256 của tệp ZIP trích xuất (B1 ký JWS), và với hồ sơ `full` thì từng tệp trùng mã băm với gói gốc.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import zipfile

from b1.datagov.catalog import PERSONAL_KEYS
from b1.datagov.redact import DROP, Redactor
from b1.records import pack

FORMAT = "b1.flight-record-export/0.1"
JSON_FILES = ("flight.json", "events.json", "surveillance.json", "audit.json")


def derive(record: dict, data: bytes, *, export_id: str, purpose: str, purpose_label: str, profile: str, exported_at: dt.datetime,
           exported_by: str, redactor: Redactor | None) -> tuple[bytes, dict]:
    z = zipfile.ZipFile(io.BytesIO(data))
    src = json.loads(z.read("manifest.json"))
    red = redactor if profile == "redacted" else None
    meta = {k: v for k, v in src.items() if k != "files"}
    if red:
        meta = red(meta)
    files, entries = [], []
    for e in src["files"]:
        if e["path"] == "summary.pdf":
            continue
        b = z.read(e["path"])
        if red and e["path"] in JSON_FILES:
            b = pack._json(red(json.loads(b)))
        files.append((e["path"], b))
        entries.append({**e, "bytes": len(b), "sha256": hashlib.sha256(b).hexdigest(),
                        "same_as_source": hashlib.sha256(b).hexdigest() == e["sha256"]})
    if red:
        pdf = pack._pdf(meta, entries)
    else:
        pdf = z.read("summary.pdf")
    files.append(("summary.pdf", pdf))
    src_pdf = next((e for e in src["files"] if e["path"] == "summary.pdf"), None)
    entries.append({"path": "summary.pdf", "media_type": "application/pdf", "class": "technical", "rows": None, "bytes": len(pdf),
                    "sha256": hashlib.sha256(pdf).hexdigest(), "description": "Trang tóm tắt, bảng mã băm",
                    "same_as_source": bool(src_pdf) and hashlib.sha256(pdf).hexdigest() == src_pdf["sha256"]})
    manifest = {
        "format": FORMAT, "export_id": export_id, "purpose": purpose, "purpose_label": purpose_label, "profile": profile,
        "exported_at": pack._iso(exported_at), "exported_by": red.alias(exported_by) if red else exported_by,
        "derived_from": {"format": src.get("format"), "record_id": record["id"], "flight_id": record["flight_id"],
                         "version": record["version"], "sha256": record["sha256"], "signature": record["signature"]},
        "redaction": ({"method": "HMAC-SHA256 theo khoá B1 và mã lần trích xuất, bí danh 'ẩn-xxxxxxxx'; cùng người cùng bí danh "
                                 "trong một lần trích xuất", "keys": sorted(PERSONAL_KEYS), "dropped": sorted(DROP),
                       "fields": red.count} if red else None),
        **{k: meta[k] for k in ("flight", "window", "counts", "limitations", "not_included") if k in meta},
        "files": entries,
    }
    stamp = exported_at.astimezone(dt.timezone.utc).timetuple()[:6]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as out:
        for path, b in [("manifest.json", pack._json(manifest))] + files:
            zi = zipfile.ZipInfo(path, date_time=stamp)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o444 << 16
            out.writestr(zi, b)
    return buf.getvalue(), manifest
