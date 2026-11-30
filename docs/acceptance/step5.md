# Nghiệm thu bước 5 trên bản sao số: AT-08, AT-07, AT-02

Chạy 2026-11-30T07:00:54 → 2026-11-30T07:06:04 (UTC) trên `http://localhost:8011`, CSDL mới. Sinh bởi `tools/at_step5_twin.py`; số liệu đầy đủ trong `step5.json`.

| Hạng mục | Tiêu chí | Kết quả |
|---|---|---|
| AT-08 thang dừng 3 cấp | Lệnh mỗi cấp tới đúng phương tiện, có nhật ký | Đạt |
| AT-07 vượt rào địa lý | Cảnh báo rồi hạ cánh; vượt ranh ≤50 m | Đạt |
| AT-02 nhiệm vụ an ninh – quốc phòng | Mọi lịch bị huỷ; mọi phương tiện đang bay nhận lệnh hạ cánh ≤5 s, bắt đầu hạ ≤30 s | Đạt |

## AT-08 thang dừng

| Cấp | Lệnh | Phạm vi | Phương tiện nhận (B1) | Phương tiện nhận sai | Rút cho phép | Tới phương tiện (s) | Xác nhận (s) | Bắt đầu thi hành (s) | Nhật ký | Kết quả |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | RTL | phương tiện A | A (https) | không | 0 | 0.03 | 0.09 | 0.43 | lệnh dừng + 1 lệnh | Đạt |
| 2 | HOLD | block-2 | B (mqtt) | không | 1 | 0.01 | 0.05 | 0.33 | lệnh dừng + 1 lệnh | Đạt |
| 3 | LAND | hành lang | A (https), B (mqtt), C (mavlink), D (https) | không | 0 | 0.02, 0.01, 0.01, 0.06 | 0.04, 0.06, 0.01, 0.08 | 0.37, 0.35, 0.33, 0.40 | lệnh dừng + 4 lệnh | Đạt |

Sau cấp 3 mọi phương tiện đã hạ cánh: có; trạng thái chuyến: A landed, B landed, C landed, D landed. Chuyến E đã cho phép chưa bay: suspended khi dừng, scheduled sau khi gỡ dừng có xác nhận (phải cho phép lại).

## AT-07 vượt rào địa lý

| Trường hợp | Cảnh báo trước (s) | Lệnh B1 | Mẫu vượt ranh → lệnh tới phương tiện (s) | Vượt ranh tối đa: quỹ đạo / telemetry (m) | Kết quả |
|---|---|---|---|---|---|
| ngang phải, HTTPS, 15 m/s | 13.4 | 1 × LAND | 0.099 | 32.4 / 32.4 | Đạt |
| dọc sang khối 2, MQTT, 15 m/s | 13.5 | 1 × LAND | 0.093 | 31.7 / 31.7 | Đạt |
| ngang trái, MAVLink, 15 m/s | 13.3 | 1 × LAND | 0.053 | 32.4 / 32.4 | Đạt |
| ngang phải, HTTPS, 25 m/s (tham khảo) | 8.0 | 1 × LAND | 0.086 | 84.4 / 84.4 | tham khảo |

Mô hình phương tiện: hãm ngang 4.0 m/s², hạ 1.5 m/s, trạm điều khiển chuyển lệnh sau 0.3 s. Đây là giả định của bản sao số; quãng vượt ranh chủ yếu do quãng hãm (v²/2a), phần của B1 là thời gian từ mẫu vượt ranh đến lúc phương tiện nhận lệnh.

## AT-02 nhiệm vụ an ninh – quốc phòng

Nhiệm vụ NV-20261130-001 ở block-1, block-2, kích hoạt trong 334.6 ms, 2 lệnh dừng khối.

| Phương tiện | Kênh | Tới phương tiện (s) | Xác nhận (s) | Bắt đầu hạ (s) | Hạ cánh xong (s) |
|---|---|---|---|---|---|
| F khối 1 HTTPS | https | 0.021 | 0.043 | 0.346 | 66.646 |
| G khối 1 MQTT | mqtt | 0.013 | 0.014 | 0.33 | 66.63 |
| H khối 2 MAVLink | mavlink | 0.007 | 0.008 | 0.353 | 66.653 |

Lịch: I (đã cho phép) → cancelled, J (đã xếp, chiều nay) → cancelled, K (khối 3) → scheduled, lịch ngày mai (kỳ xếp lịch) → cancelled.
Yêu cầu bay ngày mai: cancelled (MISSION), quyền đặt lại đến 2026-12-09T07:04:42.416385Z; khách được báo: có.
Yêu cầu mới trong lúc nhiệm vụ: not_scheduled (MISSION_MODE).
Gỡ riêng lệnh dừng của nhiệm vụ: HTTP 409; kết thúc nhiệm vụ có xác nhận: HTTP 200, lệnh dừng sau đó: lifted, lifted. Báo cáo sự cố tự nháp: SC-20261130-008.

Chuỗi nhật ký kiểm toán: `{"ok": true, "records": 146, "head": "26e0f3e6190ce24ebfab42d3c46f1cb3df9d6d5118cd90f35c2c89a6576e1176"}`
