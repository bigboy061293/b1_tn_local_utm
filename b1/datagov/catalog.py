"""Danh mục dữ liệu của B1 theo 3 nhóm (Đặc tả Mục 7.2, F-11): cá nhân, kỹ thuật, an ninh.

Mỗi kho có nhóm, dịch vụ sở hữu, thời hạn lưu (theo nhóm, cấu hình; UBND tỉnh chốt) và cách xử lý khi hết hạn. Nhật ký kiểm
toán lưu tối thiểu 5 năm (F-12) bất kể cấu hình. Gói hồ sơ, báo cáo đã ký là bằng chứng: không tự xoá, đến hạn thì báo để
người có thẩm quyền quyết.
"""
from __future__ import annotations

CLASSES = {
    "personal": "Dữ liệu cá nhân: danh tính, giấy tờ người điều khiển, khách hàng; người thao tác trong nhật ký; vị trí người điều khiển",
    "technical": "Dữ liệu kỹ thuật: telemetry, bản ghi trạm (ADS-B, Remote ID, thời tiết, phổ tần, trạng thái), quỹ đạo",
    "security": "Dữ liệu an ninh: cảnh báo, lệnh dừng, lệnh tới phương tiện, nhiệm vụ an ninh – quốc phòng, sự cố",
}

AUDIT_MIN_DAYS = 5 * 366  # F-12: nhật ký truy vết lưu 5 năm

# kho → (nhóm, dịch vụ, khi hết hạn)
STORES = {
    "telemetry.sample": ("technical", "telemetry", "xoá, chỉ khi chuyến đã có gói hồ sơ niêm phong (bằng chứng còn trong gói)"),
    "telemetry.rejected": ("technical", "telemetry", "xoá"),
    "surveillance.record": ("technical", "surveillance", "xoá (phần liên quan chuyến đã nằm trong gói hồ sơ)"),
    "monitoring.alert": ("security", "monitoring", "xoá cảnh báo đã giải toả"),
    "monitoring.event": ("security", "monitoring", "xoá"),
    "records.flight_record": ("security", "records", "không tự xoá: báo đến hạn để quyết định (bằng chứng)"),
    "records.test_report": ("security", "records", "không tự xoá: báo đến hạn để quyết định (bằng chứng)"),
    "registry.*": ("personal", "registry", "chưa tự xoá: theo hồ sơ khách hàng còn hiệu lực (thiết kế chi tiết)"),
    "identity.user_account": ("personal", "identity", "chưa tự xoá: theo vòng đời tài khoản"),
    "audit.audit_log": ("personal", "audit", f"không xoá trước {AUDIT_MIN_DAYS} ngày; chỉ ghi thêm"),
}

# Trường cá nhân trong gói hồ sơ: làm mờ khi người nhận không có quyền đọc dữ liệu cá nhân.
PERSONAL_KEYS = frozenset({
    "actor_id", "actor_label", "source_ip", "issued_by", "issued_by_label", "signed_by", "signed_by_label", "acked_by", "lifted_by",
    "resolved_by", "created_by", "created_by_label", "edited_by_label", "display_name", "user_id", "subject", "operatorId",
    "operator_id", "operatorPosition", "operator_position", "customer_id", "generated_by", "confirmed_by", "narrative",
})

PURPOSES = {
    "incident_investigation": "Điều tra sự cố",
    "test_report": "Lập, thẩm định báo cáo kết quả bay thử",
    "province_handover": "Bàn giao cho tỉnh",
    "audit": "Kiểm toán, thanh tra",
    "authority_request": "Cơ quan có thẩm quyền yêu cầu bằng văn bản",
    "customer_copy": "Cấp cho khách hàng hồ sơ chuyến của mình",
}
