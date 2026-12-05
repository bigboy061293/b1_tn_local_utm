"""Sinh tài liệu giao diện API của B1 (Markdown, tuỳ chọn PDF) từ mã nguồn.

    python tools/gen_api_docs.py              # ghi docs/api/b1-api.md
    python tools/gen_api_docs.py --pdf OUT.pdf  # thêm PDF (cần pandoc và Node có playwright)

Danh mục endpoint, quyền, scope, tham số và lược đồ lấy từ ứng dụng FastAPI `b1.app` (cùng nguồn với
api/l6-core.openapi.json) và các hợp đồng YAML trong api/. Phần viết tay nằm ở docs/api/intro.md và docs/api/channels-open.md.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import subprocess
import sys
import tempfile

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.routing import APIRoute  # noqa: E402

from b1.app import create_app  # noqa: E402
from b1.identity.roles import GRANTS, PRIVILEGED, Perm, Role  # noqa: E402

DOCS = ROOT / "docs" / "api"
OUT_MD = DOCS / "b1-api.md"
CONTRACTS = [  # (tệp, tiền tố đường dẫn thật trong B1, tên ngắn)
    ("i07-telemetry.openapi.yaml", "/telemetry", "I-07"),
    ("i06-ris-station.openapi.yaml", "/ris", "I-06"),
    ("i10-netrid-device.openapi.yaml", "", "I-10"),
    ("i01-i09-province-training.openapi.yaml", "/gateway", "I-01/I-09"),
]
METHODS = ("get", "post", "put", "patch", "delete")

# Thứ tự nhóm trong Phần 5 và lời dẫn của từng nhóm.
GROUPS: list[tuple[str, str]] = [
    ("Chung", "Thông tin chung và khoá công khai của B1."),
    ("Danh tính", "Tài khoản, tổ chức, vai trò (F-12). Tài khoản phải được cấp ở đây trước khi đăng nhập được."),
    ("Nhật ký truy vết", "Nhật ký có chuỗi mã băm, giữ ≥5 năm (F-12)."),
    ("Đăng ký và hồ sơ", "Hồ sơ khách hàng, người điều khiển, phương tiện, giấy tờ, kiểm tra tuân thủ (F-01)."),
    ("Xếp lịch", "Yêu cầu bay, hàng chờ, kỳ xếp lịch (F-02)."),
    ("Thông báo", "Thông báo cho khách hàng."),
    ("I-01 Cổng tỉnh", "Cổng đăng ký bay của tỉnh gửi hồ sơ vào B1. Hợp đồng nháp: `api/i01-i09-province-training.openapi.yaml`."),
    ("Chuyến bay", "Chuyến bay, cho phép cất cánh (F-04), ý định bay F3548, thời tiết."),
    ("Lịch trực", "Ca trực của Trưởng bộ phận và Cán bộ an toàn bay trực ban."),
    ("Rủi ro thời tiết", "Đánh giá thời tiết được bay / thận trọng / không bay."),
    ("Vùng trời", "Khối vùng trời, ràng buộc, rào địa lý, kích hoạt khối và gói dữ liệu kích hoạt (F-03, I-05)."),
    ("I-07 Telemetry", "Bộ chuyển đổi telemetry, trạm điều khiển của khách. Hợp đồng: `api/i07-telemetry.openapi.yaml`."),
    ("Telemetry (vận hành)", "Đọc telemetry đã lưu cho vận hành và khách hàng."),
    ("Kiểm tra tuân thủ CT-1…8", "Phiên kiểm tra tuân thủ bộ phát telemetry."),
    ("I-06 Trạm RIS", "Máy tính tại 5 trạm RIS. Hợp đồng: `api/i06-ris-station.openapi.yaml`."),
    ("Giám sát", "Vết giám sát, trạm, suy giảm, cảnh báo, bản đồ trực tiếp (F-05, F-06)."),
    ("Thang dừng, nhiệm vụ, sự cố", "Lệnh dừng 3 cấp (F-07), nhiệm vụ an ninh – quốc phòng (F-08), lệnh xuống, báo cáo sự cố (F-09)."),
    ("Hồ sơ chuyến bay, bằng chứng", "Gói hồ sơ niêm phong, phát lại, báo cáo kết quả bay thử, báo cáo tháng (F-09, F-10)."),
    ("I-10 Network Remote ID (chờ duyệt)", "Duyệt thiết bị và kênh lệnh qua thiết bị Network Remote ID. **[tạm]** chờ Phụ lục 07. "
     "Hợp đồng: `api/i10-netrid-device.openapi.yaml`."),
    ("Quản lý dữ liệu", "Danh mục, thời hạn lưu, sao lưu, trích xuất (F-11)."),
    ("I-03 Chỉ đọc cho cơ quan quản lý", "API chỉ đọc cho tỉnh và cơ quan quản lý."),
    ("USS (F3548)", "API USS của B1 theo ASTM F3548-21 cho USS khác. Lược đồ thân và phản hồi theo chuẩn."),
    ("Network Remote ID (F3411)", "B1 là Remote ID Service Provider theo ASTM F3411-22a."),
    ("Kiểm thử InterUSS", "API cho bộ kiểm thử tuân thủ `uss_qualifier` (flight_planning, RID injection, versioning). "
     "Chỉ bật trong môi trường thử."),
    ("Giám sát vận hành", "Kiểm tra sống, sẵn sàng, chỉ số Prometheus."),
]

# Mô tả tiếng Việt cho endpoint chưa có docstring trong mã.
SUMMARY_VI = {
    "GET /v1/me": "Thông tin tài khoản đang đăng nhập: vai trò, tổ chức, trạng thái MFA.",
    "POST /v1/organizations": "Tạo tổ chức.",
    "POST /v1/users": "Cấp tài khoản (gắn với `iss`, `sub` của bên cấp danh tính).",
    "GET /v1/users/{user_id}": "Xem một tài khoản và vai trò của tài khoản.",
    "POST /v1/users/{user_id}/roles": "Gán vai trò, có thời hạn hiệu lực.",
    "DELETE /v1/users/{user_id}/roles/{assignment_id}": "Thu hồi một vai trò đã gán.",
    "POST /v1/users/{user_id}/disable": "Khoá tài khoản.",
    "GET /v1/audit": "Tra cứu nhật ký truy vết.",
    "POST /v1/registry/customers": "Lập hồ sơ khách hàng, đặt hạng.",
    "PATCH /v1/registry/customers/{customer_id}": "Sửa hồ sơ khách hàng.",
    "GET /v1/registry/customers/me": "Hồ sơ khách hàng của tài khoản đang đăng nhập.",
    "POST /v1/registry/pilots": "Khách hàng khai báo người điều khiển.",
    "GET /v1/registry/pilots": "Danh sách người điều khiển (khách hàng chỉ thấy của mình).",
    "POST /v1/registry/aircraft": "Khách hàng khai báo phương tiện bay.",
    "GET /v1/registry/aircraft": "Danh sách phương tiện (khách hàng chỉ thấy của mình).",
    "GET /v1/registry/aircraft/{aircraft_id}": "Xem một phương tiện.",
    "PATCH /v1/registry/aircraft/{aircraft_id}": "Sửa thông tin phương tiện.",
    "POST /v1/registry/documents": "Nộp giấy tờ (vào trạng thái đã nộp, chờ xác nhận).",
    "GET /v1/registry/documents": "Danh sách giấy tờ.",
    "POST /v1/registry/documents/{document_id}/verify": "Xác nhận hoặc từ chối giấy tờ.",
    "POST /v1/registry/aircraft/{aircraft_id}/verify-device": "Xác nhận thiết bị quản lý hoạt động bay của phương tiện.",
    "POST /v1/scheduling/requests": "Gửi yêu cầu bay (khung giờ, khối). Giấy phép phải có trước, nếu không bị chặn khi gửi.",
    "GET /v1/scheduling/requests": "Danh sách yêu cầu bay.",
    "GET /v1/scheduling/requests/{request_id}": "Xem một yêu cầu bay và các mục còn thiếu.",
    "POST /v1/scheduling/requests/{request_id}/recheck": "Khách hàng xin kiểm lại hồ sơ của yêu cầu sau khi bổ sung.",
    "POST /v1/scheduling/requests/{request_id}/cancel": "Huỷ yêu cầu bay (khách hàng huỷ của mình, Trưởng bộ phận huỷ bất kỳ).",
    "GET /v1/scheduling/runs/{run_id}": "Kết quả một kỳ xếp lịch.",
    "GET /v1/scheduling/params": "Tham số xếp lịch đang dùng.",
    "PUT /v1/scheduling/params/{key}": "Đổi một tham số xếp lịch.",
    "GET /v1/notifications": "Thông báo của khách hàng.",
    "POST /v1/notifications/{notification_id}/read": "Đánh dấu đã đọc.",
    "POST /gateway/v1/applications": "Cổng tỉnh gửi một hồ sơ đăng ký chuyến bay. Gửi lại cùng `externalRef` trả kết quả cũ; "
                                     "khách hàng chưa có hồ sơ trong B1 bị từ chối `CUSTOMER_UNKNOWN`.",
    "GET /gateway/v1/applications/{application_id}": "Trạng thái hồ sơ, kết quả kiểm tra và lịch đã xếp.",
    "GET /v1/flights/{flight_id}": "Xem một chuyến bay.",
    "GET /v1/flights/{flight_id}/clearance": "Bản ghi cho phép cất cánh đã ký (JWS).",
    "POST /v1/duty/shifts": "Tạo ca trực.",
    "GET /v1/duty/shifts": "Danh sách ca trực.",
    "POST /v1/duty/shifts/{shift_id}/cancel": "Huỷ ca trực.",
    "GET /v1/airspace/blocks": "Danh sách khối vùng trời của hành lang.",
    "GET /v1/airspace/constraints": "Ràng buộc vùng trời (vùng cấm, hạn chế).",
    "GET /v1/airspace/state": "Trạng thái hiện tại của mọi khối, kèm số thứ tự sự kiện cuối.",
    "GET /v1/airspace/geofence": "Rào địa lý đang áp dụng.",
    "POST /v1/airspace/activations": "Lập một đợt kích hoạt khối.",
    "GET /v1/airspace/activations": "Danh sách đợt kích hoạt.",
    "GET /v1/airspace/activations/{activation_id}": "Xem một đợt kích hoạt.",
    "POST /v1/airspace/activations/{activation_id}/coordination": "Ghi kết quả hiệp đồng với cơ quan điều hành bay.",
    "POST /v1/airspace/activations/{activation_id}/activate": "Kích hoạt khối sau hiệp đồng.",
    "POST /v1/airspace/activations/{activation_id}/close": "Đóng khối.",
    "POST /v1/airspace/activations/{activation_id}/cancel": "Huỷ đợt kích hoạt.",
    "GET /v1/airspace/events": "Sự kiện vùng trời sau một số thứ tự (đọc bù khi mất luồng SSE).",
    "POST /v1/ct-sessions": "Mở phiên kiểm tra tuân thủ CT-1…8 cho một phương tiện.",
    "GET /v1/ct-sessions/{session_id}": "Xem phiên kiểm tra.",
    "POST /v1/ct-sessions/{session_id}/evaluate": "Chấm kết quả CT-1…8 của phiên.",
    "POST /ris/v1/stations/{station_id}/records": "Trạm gửi một lô bản ghi đã chuẩn hoá (gửi bù hoặc thử nghiệm).",
    "GET /v1/alerts": "Danh sách cảnh báo.",
    "GET /v1/alerts/events": "Sự kiện cảnh báo (đọc bù).",
    "GET /v1/live": "Ảnh chụp bản đồ trực tiếp: chuyến, vết, cảnh báo đang mở.",
    "GET /v1/stops": "Danh sách lệnh dừng.",
    "GET /v1/stops/{stop_id}": "Xem một lệnh dừng.",
    "GET /v1/missions": "Danh sách nhiệm vụ.",
    "GET /v1/missions/{mission_id}": "Xem một nhiệm vụ.",
    "POST /v1/missions/{mission_id}/end": "Kết thúc chế độ phục vụ nhiệm vụ.",
    "GET /v1/commands": "Danh sách lệnh đã gửi tới phương tiện và trạng thái xác nhận, thi hành.",
    "GET /v1/commands/{command_id}": "Xem một lệnh.",
    "GET /v1/incidents": "Danh sách báo cáo sự cố.",
    "GET /v1/incidents/{incident_id}": "Xem một báo cáo sự cố.",
    "POST /telemetry/v1/flights/{flight_id}/commands/{command_id}/ack": "Trạm điều khiển xác nhận đã nhận lệnh (chấp nhận hoặc từ chối, nêu lý do).",
    "GET /v1/flights/{flight_id}/records": "Các phiên bản gói hồ sơ của chuyến.",
    "GET /v1/records/{record_id}": "Xem một gói hồ sơ (siêu dữ liệu, mã băm).",
    "GET /v1/reports": "Danh sách báo cáo kết quả bay thử.",
    "GET /v1/reports/{report_id}": "Xem một báo cáo kết quả bay thử.",
    "GET /v1/reports/{report_id}/pdf": "Tải PDF báo cáo kết quả bay thử.",
    "GET /v1/period-reports": "Danh sách báo cáo tháng, đột xuất.",
    "GET /v1/period-reports/{report_id}": "Xem một báo cáo tháng, đột xuất.",
    "GET /v1/period-reports/{report_id}/pdf": "Tải PDF báo cáo tháng, đột xuất.",
    "GET /v1/netrid/devices": "Danh sách thiết bị Network Remote ID đã duyệt.",
    "POST /v1/netrid/devices/{device_id}/revoke": "Thu hồi thiết bị. Muốn đổi khoá thì thu hồi rồi đăng ký lại.",
    "POST /netrid/v1/devices/{device_id}/interventions/{command_id}/ack": "Thiết bị xác nhận (chấp nhận hoặc từ chối) một lệnh.",
    "GET /healthz": "Tiến trình còn chạy. Không đọc CSDL.",
    "GET /readyz": "Sẵn sàng phục vụ: CSDL, vòng kiểm giám sát, kênh MQTT, MAVLink, khoá ký. 503 khi chưa.",
    "GET /metrics": "Chỉ số Prometheus. Không chứa dữ liệu cá nhân hay mã chuyến.",
    "GET /flight_planning/v1/status": "Trạng thái giao diện flight_planning của B1.",
    "PUT /flight_planning/v1/flight_plans/{flight_plan_id}": "Bộ kiểm thử tạo hoặc sửa kế hoạch bay.",
    "DELETE /flight_planning/v1/flight_plans/{flight_plan_id}": "Bộ kiểm thử xoá kế hoạch bay.",
    "POST /flight_planning/v1/clear_area_requests": "Bộ kiểm thử xoá mọi kế hoạch trong một vùng.",
    "PUT /rid/injection/tests/{test_id}": "Bộ kiểm thử nạp chuyến bay giả lập cho Network Remote ID.",
    "DELETE /rid/injection/tests/{test_id}/{version}": "Bộ kiểm thử xoá chuyến giả lập.",
    "GET /v1/disclaimers": "Các câu miễn trừ hiển thị trên giao diện (ví dụ: cho phép cất cánh không phải phép bay).",
}

ROLE_VI = {
    "corridor_head": "Trưởng bộ phận", "duty_safety_officer": "Cán bộ an toàn bay trực ban",
    "radio_network_engineer": "Kỹ sư vô tuyến và mạng", "it_engineer": "Kỹ sư CNTT",
    "flight_test_technician": "Kỹ thuật viên bay thử", "customer_operator": "Khách hàng (khai thác)",
    "customer_training": "Khách hàng (đào tạo)", "regulator": "Cơ quan quản lý",
    "low_altitude_coordination": "Điều phối bay tầm thấp", "auditor": "Kiểm toán",
    "province_portal": "Cổng tỉnh (máy)", "ris_station": "Trạm RIS (máy)",
}


# ---------- thu thập từ ứng dụng ----------

def _routes(rs, prefix=""):
    for r in rs:
        if type(r).__name__ == "_IncludedRouter":  # FastAPI ≥0.120
            ctx = r.include_context
            p = ctx.get("prefix", "") if isinstance(ctx, dict) else getattr(ctx, "prefix", "")
            yield from _routes(r.original_router.routes, prefix + (p or ""))
        elif isinstance(r, APIRoute):
            yield prefix, r


def _walk(dep, out: dict):
    c = dep.call
    if c is not None:
        q = getattr(c, "__qualname__", "")
        for cell in getattr(c, "__closure__", None) or ():
            try:
                v = cell.cell_contents
            except ValueError:
                continue
            if isinstance(v, tuple) and v and isinstance(v[0], Perm):
                out["perms"].update(x.value for x in v)
            elif isinstance(v, tuple) and v and all(isinstance(x, str) for x in v) and "require_scope" in q:
                out["scopes"].update(v)
        if q == "current_principal":
            out["oidc"] = True
        if q == "device_auth":
            out["device"] = True
    for d in dep.dependencies:
        _walk(d, out)


def collect_security(app) -> dict[str, dict]:
    res = {}
    for pre, r in _routes(app.routes):
        if not r.include_in_schema:
            continue
        out = {"perms": set(), "scopes": set(), "oidc": False, "device": False}
        _walk(r.dependant, out)
        for m in r.methods:
            res[f"{m} {pre}{r.path}"] = out
    return res


def perm_comments() -> dict[str, str]:
    src = (ROOT / "b1" / "identity" / "roles.py").read_text(encoding="utf-8")
    out = {}
    for m in re.finditer(r'^\s+[A-Z_]+ = "([a-z_.]+)"\s*#\s*(.+)$', src, re.M):
        out[m.group(1)] = m.group(2).strip()
    return out


# ---------- hiển thị lược đồ ----------

def esc(s) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ").strip()


def type_of(sch: dict) -> str:
    if not sch:
        return "bất kỳ"
    if "$ref" in sch:
        n = sch["$ref"].rsplit("/", 1)[-1]
        return f"`{n}`"
    if "anyOf" in sch or "oneOf" in sch:
        parts = [x for x in sch.get("anyOf", sch.get("oneOf")) if x.get("type") != "null"]
        nullable = len(parts) != len(sch.get("anyOf", sch.get("oneOf", [])))
        t = " \\| ".join(type_of(x) for x in parts)
        return t + (" \\| null" if nullable else "")
    if "allOf" in sch and len(sch["allOf"]) == 1:
        return type_of(sch["allOf"][0])
    if "const" in sch:
        return f"`{sch['const']}`"
    if "enum" in sch:
        return "một trong " + ", ".join(f"`{v}`" for v in sch["enum"])
    t = sch.get("type", "object")
    if isinstance(t, list):
        nn = [x for x in t if x != "null"]
        return " \\| ".join(nn) + (" \\| null" if "null" in t else "")
    if t == "array":
        return f"mảng {type_of(sch.get('items', {}))}"
    if sch.get("format"):
        return f"{t} ({sch['format']})"
    return t


def constraints(sch: dict) -> str:
    bits = []
    for x in [sch] + [y for y in sch.get("anyOf", []) if y.get("type") != "null"]:
        for k, label in (("minimum", "≥"), ("exclusiveMinimum", ">"), ("maximum", "≤"), ("exclusiveMaximum", "<")):
            if k in x:
                v = x[k]
                bits.append(f"{label} {int(v) if isinstance(v, float) and v.is_integer() else v}")
        if "minLength" in x:
            bits.append(f"dài ≥ {x['minLength']}")
        if "maxLength" in x:
            bits.append(f"dài ≤ {x['maxLength']}")
        if "minItems" in x:
            bits.append(f"≥ {x['minItems']} phần tử")
        if "maxItems" in x:
            bits.append(f"≤ {x['maxItems']} phần tử")
        if "pattern" in x:
            bits.append(f"mẫu `{x['pattern']}`")
    if "default" in sch and sch["default"] is not None:
        bits.append(f"mặc định `{json.dumps(sch['default'], ensure_ascii=False)}`")
    return "; ".join(bits)


def fields_table(sch: dict, lines: list[str]):
    props = sch.get("properties") or {}
    if not props:
        lines.append("Đối tượng JSON tự do (B1 kiểm lược đồ trong mã)." if sch.get("additionalProperties") is not False
                     else "Không có trường.")
        lines.append("")
        return
    lines += ["| Trường | Kiểu | Bắt buộc | Mô tả |", "|--------------|---------------|----|------------------------------|"]
    _rows(sch, "", lines, 0)
    lines.append("")


def _rows(sch: dict, prefix: str, lines: list[str], depth: int):
    req = set(sch.get("required") or [])
    for k, v in (sch.get("properties") or {}).items():
        d = v.get("description") or ""
        c = constraints(v)
        desc = "; ".join(x for x in (esc(d), esc(c)) if x)
        lines.append(f"| `{prefix}{k}` | {type_of(v)} | {'có' if k in req else ''} | {desc} |")
        if depth < 3:
            if v.get("properties"):
                _rows(v, f"{prefix}{k}.", lines, depth + 1)
            elif v.get("type") == "array" and (v.get("items") or {}).get("properties"):
                _rows(v["items"], f"{prefix}{k}[].", lines, depth + 1)
            else:
                for alt in v.get("oneOf") or v.get("anyOf") or []:
                    if alt.get("properties"):
                        _rows(alt, f"{prefix}{k}.", lines, depth + 1)


def schema_block(name: str, sch: dict, lines: list[str], level: str = "###"):
    lines.append(f"{level} {name}")
    lines.append("")
    if sch.get("description"):
        lines.append(sch["description"].strip())
        lines.append("")
    if "enum" in sch:
        lines.append("Giá trị: " + ", ".join(f"`{v}`" for v in sch["enum"]))
        lines.append("")
        return
    if sch.get("type") == "array":
        lines.append(f"Mảng {type_of(sch.get('items', {}))}. {constraints(sch)}")
        lines.append("")
        return
    if "oneOf" in sch or "anyOf" in sch:
        lines.append("Một trong: " + type_of(sch))
        lines.append("")
        if not sch.get("properties"):
            return
    fields_table(sch, lines)


# ---------- hợp đồng YAML ----------

def norm(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "{}", path)


def load_contracts():
    specs, ops = {}, {}
    for fn, prefix, short in CONTRACTS:
        s = yaml.safe_load((ROOT / "api" / fn).read_text(encoding="utf-8"))
        specs[fn] = (s, short)
        for p, item in s.get("paths", {}).items():
            for m, o in item.items():
                if m in METHODS:
                    ops[f"{m.upper()} {norm(prefix + p)}"] = (fn, short, p, o)
    return specs, ops


def body_ref(o: dict) -> str | None:
    sch = (o.get("requestBody") or {}).get("content", {}).get("application/json", {}).get("schema") or {}
    if "$ref" in sch:
        return sch["$ref"].rsplit("/", 1)[-1]
    if "oneOf" in sch:
        return " hoặc ".join(x["$ref"].rsplit("/", 1)[-1] for x in sch["oneOf"] if "$ref" in x)
    return None


def resp_summary(responses: dict) -> list[str]:
    out = []
    for code, r in responses.items():
        sch = None
        for ct, c in (r.get("content") or {}).items():
            s = c.get("schema") or {}
            if "$ref" in s or s.get("type") == "array":
                sch = type_of(s)
            elif ct != "application/json":
                sch = f"`{ct}`"
        out.append(f"{code}" + (f" ({esc(r.get('description', ''))})" if r.get("description") and
                                r.get("description") not in ("Successful Response", "Validation Error") else "")
                   + (f": {sch}" if sch else ""))
    return out


# ---------- dựng tài liệu ----------

def perms_section() -> str:
    com = perm_comments()
    lines = ["| Quyền | Nội dung | Vai trò được cấp | MFA |", "|--------------|--------------------|--------------------|-----|"]
    for p in Perm:
        roles = ", ".join(ROLE_VI[r.value] for r in Role if r in GRANTS[p])
        lines.append(f"| `{p.value}` | {esc(com.get(p.value, ''))} | {roles} | {'bắt buộc' if p in PRIVILEGED else ''} |")
    return "\n".join(lines)


def security_line(key: str, sec: dict) -> str:
    if not sec:
        return "không rõ"
    if sec["scopes"]:
        return "token hệ sinh thái UTM, scope: " + " hoặc ".join(f"`{s}`" for s in sorted(sec["scopes"]))
    if sec["device"]:
        return "`Authorization: Device <JWS>` (Mục 3.5)"
    if sec["perms"]:
        ps = sorted(sec["perms"])
        mfa = all(Perm(x) in PRIVILEGED for x in ps)
        return "OIDC; quyền " + " hoặc ".join(f"`{x}`" for x in ps) + (" (MFA)" if mfa else "")
    if sec["oidc"]:
        return "OIDC; mọi tài khoản đã cấp"
    if key.endswith("/metrics"):
        return "token Prometheus hoặc máy cục bộ"
    return "không cần"


def short_sec(sec: dict) -> str:
    if not sec:
        return ""
    if sec["scopes"]:
        return ", ".join(sorted(sec["scopes"]))
    if sec["device"]:
        return "Device JWS"
    if sec["perms"]:
        return ", ".join(sorted(sec["perms"]))
    return "đã đăng nhập" if sec["oidc"] else "—"


def endpoints_section(spec: dict, sec: dict, contract_ops: dict) -> tuple[str, set[str], list[str]]:
    by_tag: dict[str, list] = {}
    for p, item in spec["paths"].items():
        for m, o in item.items():
            by_tag.setdefault((o.get("tags") or ["Khác"])[0], []).append((m.upper(), p, o))
    order = [g for g, _ in GROUPS] + [t for t in by_tag if t not in dict(GROUPS)]
    intro = dict(GROUPS)
    used_inline: set[str] = set()
    impl_contract = set()
    L = ["# 5. Danh mục endpoint", "",
         f"Phần này sinh tự động từ mã: {sum(len(v) for v in by_tag.values())} endpoint trong {len(by_tag)} nhóm. "
         "Cột \"Quyền / scope\" ghi quyền (API lõi, Mục 3.3), scope (API USS, RID) hoặc cách xác thực khác. "
         "Người gọi cần một trong các giá trị ghi ở đó.", ""]
    # bảng tổng hợp
    L += ["## 5.1. Bảng tổng hợp", ""]
    for tag in order:
        if tag not in by_tag:
            continue
        L += [f"#### {tag}", "", "| Phương thức | Đường dẫn | Quyền / scope |", "|-------|----------------------------------------|---------------------------|"]
        for m, p, o in by_tag[tag]:
            L.append(f"| {m} | `{p}` | {esc(short_sec(sec.get(f'{m} {p}')))} |")
        L.append("")
    # chi tiết
    n = 1
    for tag in order:
        if tag not in by_tag:
            continue
        n += 1
        L += [f"## 5.{n}. {tag}", ""]
        if intro.get(tag):
            L += [intro[tag], ""]
        for m, p, o in by_tag[tag]:
            key = f"{m} {p}"
            L += [f"### {m} {p}", ""]
            desc = (o.get("description") or SUMMARY_VI.get(key) or o.get("summary", "")).strip()
            L += [desc, ""]
            L += [f"- **Xác thực:** {security_line(key, sec.get(key))}"]
            c = contract_ops.get(f"{m} {norm(p)}")
            if c:
                fn, short, cp, co = c
                impl_contract.add(f"{fn} {cp} {m}")
                L += [f"- **Hợp đồng {short}:** `{fn}`, `{m} {cp}`"]
            L.append("")
            params = o.get("parameters") or []
            if params:
                L += ["| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |", "|--------------|------|-------------|----|------------------------------|"]
                for prm in params:
                    s = prm.get("schema", {})
                    d = prm.get("description") or s.get("description") or ""
                    cs = constraints(s)
                    L.append(f"| `{prm['name']}` | {prm['in']} | {type_of(s)} | {'có' if prm.get('required') else ''} | "
                             f"{'; '.join(x for x in (esc(d), esc(cs)) if x)} |")
                L.append("")
            rb = o.get("requestBody")
            if rb:
                sch = next(iter(rb.get("content", {}).values()), {}).get("schema", {})
                ref = sch.get("$ref", "").rsplit("/", 1)[-1] if "$ref" in sch else None
                cref = body_ref(c[3]) if c else None
                if ref:
                    used_inline.add(ref)
                    L += [f"**Thân yêu cầu:** `{ref}`", ""]
                    fields_table(spec["components"]["schemas"][ref], L)
                elif cref:
                    L += [f"**Thân yêu cầu:** `{cref}` theo hợp đồng {c[1]} (Phụ lục B). B1 kiểm lược đồ này trong mã.", ""]
                else:
                    std = re.search(r"\(([A-Z][A-Za-z]+(Parameters|Request|Report))\)", o.get("description") or "")
                    L += [f"**Thân yêu cầu:** " + (f"`{std.group(1)}` theo chuẩn ASTM." if std else
                                                   "đối tượng JSON; lược đồ theo chuẩn hoặc kiểm trong mã."), ""]
            resp = resp_summary(o.get("responses", {}))
            if c:
                cresp = resp_summary(c[3].get("responses", {}))
                if cresp:
                    resp = cresp
                    L += ["**Phản hồi (theo hợp đồng):** " + "; ".join(resp), ""]
            elif resp:
                L += ["**Phản hồi:** " + "; ".join(resp), ""]
    # hợp đồng chưa triển khai
    missing = []
    for k, (fn, short, cp, co) in contract_ops.items():
        m = k.split()[0]
        if f"{fn} {cp} {m}" not in impl_contract:
            missing.append(f"| {short} | `{m} {cp}` | {esc(co.get('summary', ''))} | `{fn}` |")
    if missing:
        n += 1
        L += [f"## 5.{n}. Có trong hợp đồng, chưa triển khai", "",
              "Các thao tác dưới đây có trong hợp đồng YAML nhưng chưa có trong mã của B1.", "",
              "| Giao diện | Thao tác | Nội dung | Tệp |", "|---|---|---|---|", *missing, ""]
    return "\n".join(L), used_inline, missing


def appendix_a(spec: dict, used_inline: set[str]) -> str:
    L = ["# Phụ lục A. Lược đồ dữ liệu của API lõi", "",
         "Lược đồ lồng trong thân yêu cầu ở Phần 5 (các lược đồ thân yêu cầu cấp ngoài cùng đã trình bày tại endpoint).", ""]
    for name, sch in sorted(spec["components"]["schemas"].items()):
        if name in used_inline:
            continue
        schema_block(name.replace("b1__", "").replace("__", "."), sch, L)
    return "\n".join(L)


def appendix_b(specs: dict) -> str:
    L = ["# Phụ lục B. Lược đồ trong các hợp đồng giao diện", "",
         "Sinh từ các tệp YAML trong `api/`. Các hợp đồng này là bản nháp, xem Phần 7.", ""]
    i = 0
    for fn, (s, short) in specs.items():
        i += 1
        info = s["info"]
        L += [f"## B.{i}. {short}: {info['title']} (phiên bản {info.get('version')})", "", f"Tệp `api/{fn}`.", ""]
        sec = s.get("components", {}).get("securitySchemes") or {}
        for k, v in sec.items():
            if v.get("type") == "oauth2":
                scopes = v["flows"].get("clientCredentials", {}).get("scopes", {})
                L += [f"Xác thực trong hợp đồng: OAuth 2.0 client credentials, scope "
                      + ", ".join(f"`{x}` ({esc(d)})" for x, d in scopes.items()) + ".", ""]
            else:
                L += [f"Xác thực trong hợp đồng: {v.get('type')} {esc(v.get('description', ''))}", ""]
        for name, sch in (s.get("components", {}).get("schemas") or {}).items():
            schema_block(name, sch, L, "###")
    return "\n".join(L)


def cover(spec: dict, n_ops: int) -> str:
    rev = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    today = dt.date.today().isoformat()
    return f"""---
title: "Tài liệu giao diện API hệ thống B1"
abstract-title: ""
subtitle: "UTM địa phương hành lang bay tầm thấp Tây Ninh"
date: "{today}"
abstract: |
  | | |
  |---|---|
  | Phiên bản API | {spec['info']['version']} (OpenAPI {spec.get('openapi')}) |
  | Mã nguồn | `bigboy061293/b1_tn_local_utm`, commit `{rev or '?'}` |
  | Số endpoint | {n_ops} |
  | Ngày phát hành | {today} |
  | Trạng thái | Bản phát hành cho tích hợp thử; các mục **[tạm]**, **[giả định]** chưa chốt (Phần 7) |
---

"""


def build_md() -> str:
    app = create_app(create_schema=False)
    spec = app.openapi()
    sec = collect_security(app)
    specs, contract_ops = load_contracts()
    n_ops = sum(len(v) for v in spec["paths"].values())
    intro = (DOCS / "intro.md").read_text(encoding="utf-8").replace("<!-- GEN:PERMS -->", perms_section())
    ep, used, _ = endpoints_section(spec, sec, contract_ops)
    tail = (DOCS / "channels-open.md").read_text(encoding="utf-8")
    return "\n\n".join([cover(spec, n_ops), intro, ep, tail, appendix_a(spec, used), appendix_b(specs)]) + "\n"


CSS = r"""
@page { size: A4; margin: 18mm 16mm 18mm 16mm; }
body { font-family: "Liberation Sans", "DejaVu Sans", Arial, sans-serif; font-size: 9.6pt; line-height: 1.42; color: #1d1d1f; }
header#title-block-header { page-break-after: always; padding-top: 70mm; }
h1.title { font-size: 25pt; margin: 0 0 4mm; color: #0b3d6e; }
p.subtitle { font-size: 14pt; color: #444; margin: 0 0 8mm; }
p.date { color: #666; }
nav#TOC { page-break-after: always; }
nav#TOC::before { content: "Mục lục"; display: block; font-size: 17pt; font-weight: bold; color: #0b3d6e; margin-bottom: 4mm; }
nav#TOC ul { list-style: none; padding-left: 4mm; margin: 0; }
nav#TOC > ul > li { margin-top: 1.5mm; font-weight: bold; }
nav#TOC > ul > li li { font-weight: normal; }
nav#TOC a { color: #1d1d1f; text-decoration: none; }
h1 { font-size: 17pt; color: #0b3d6e; border-bottom: 2px solid #0b3d6e; padding-bottom: 1.5mm; page-break-before: always; margin-top: 0; }
h2 { font-size: 13pt; color: #0b3d6e; margin-top: 7mm; }
h3 { font-size: 10.4pt; margin: 6mm 0 1.5mm; padding: 1.2mm 2mm; background: #eef3f8; border-left: 3px solid #0b3d6e;
     font-family: "DejaVu Sans Mono", "Liberation Mono", monospace; font-weight: bold; page-break-after: avoid; }
code { font-family: "DejaVu Sans Mono", "Liberation Mono", monospace; font-size: 8.4pt; background: #f3f3f5; padding: 0 1px; border-radius: 2px; }
pre { background: #f6f7f9; border: 1px solid #e1e4e8; padding: 2.5mm; font-size: 8.2pt; white-space: pre-wrap; page-break-inside: avoid; }
pre code { background: none; }
table { border-collapse: collapse; width: 100%; margin: 2mm 0 3mm; font-size: 8.6pt; page-break-inside: auto; }
tr { page-break-inside: avoid; }
th, td { border: 1px solid #d0d5dc; padding: 1.1mm 1.6mm; vertical-align: top; text-align: left; }
th { background: #e6edf5; }
td code { word-break: break-all; }
.abstract { margin-top: 14mm; }
.abstract-title { display: none; }
.abstract table { width: 75%; font-size: 9.5pt; }
.abstract thead { display: none; }
h4 { font-size: 10pt; margin: 4mm 0 1mm; page-break-after: avoid; }
ul { padding-left: 5mm; }
a { color: #0b3d6e; }
"""

PRINT_JS = r"""
const { chromium } = require('playwright');
(async () => {
  const [,, html, pdf, footer] = process.argv;
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.goto('file://' + html, { waitUntil: 'load' });
  await p.pdf({ path: pdf, format: 'A4', printBackground: true, displayHeaderFooter: true,
    margin: { top: '18mm', bottom: '18mm', left: '16mm', right: '16mm' },
    headerTemplate: '<div></div>',
    footerTemplate: `<div style="font-size:7.5pt;color:#777;width:100%;padding:0 16mm;display:flex;justify-content:space-between;font-family:Liberation Sans,sans-serif"><span>${footer}</span><span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>` });
  await b.close();
})();
"""


def build_pdf(md_path: pathlib.Path, pdf_path: pathlib.Path):
    with tempfile.TemporaryDirectory() as td:
        tdp = pathlib.Path(td)
        (tdp / "style.css").write_text(CSS, encoding="utf-8")
        html = tdp / "b1-api.html"
        subprocess.run(["pandoc", str(md_path), "-f", "markdown-implicit_figures", "-t", "html5", "--standalone", "--toc",
                        "--toc-depth=2", "--columns=40", "--css", str(tdp / "style.css"), "--embed-resources", "-o", str(html)], check=True)
        js = tdp / "print.js"
        js.write_text(PRINT_JS, encoding="utf-8")
        subprocess.run(["node", str(js), str(html), str(pdf_path.resolve()), "Tài liệu giao diện API B1"], check=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf", type=pathlib.Path, help="ghi thêm PDF")
    a = ap.parse_args()
    OUT_MD.write_text(build_md(), encoding="utf-8")
    print(f"đã ghi {OUT_MD.relative_to(ROOT)}")
    if a.pdf:
        build_pdf(OUT_MD, a.pdf)
        print(f"đã ghi {a.pdf}")
