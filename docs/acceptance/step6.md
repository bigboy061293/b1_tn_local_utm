# Nghiệm thu bước 6 trên bản sao số

Chạy 2026-11-30T19:29:20 → 2026-11-30T19:31:48 (UTC) trên `http://localhost:8011`, CSDL mới. Sinh bởi `tools/at_step6_twin.py`; số liệu đầy đủ trong `step6.json`.

| Hạng mục | Tiêu chí | Kết quả |
|---|---|---|
| AT-11 phát lại | Mở một chuyến ≤60 s; ≥10 Hz; đọc đúng gói có mã băm | Đạt |
| AT-11 trích xuất | Tự động làm mờ; xuất đủ định dạng; mục đích bắt buộc; mã băm, chữ ký | Đạt |
| AT-12 tài khoản chỉ đọc | Xem được (I-03, màn hình), không sửa được (mọi thao tác ghi bị từ chối) | Đạt |
| F-10 báo cáo kết quả bay thử | Nháp ≤1 giờ sau hạ cánh, 11 nhóm, có giới hạn phép đo, ký, PDF đúng mã băm | Đạt |

## Phát lại một chuyến 30 phút

Chuyến 30.4 phút, 17806 mẫu (10 Hz, có đoạn đường truyền suy giảm, khoảng mất dữ liệu 20 giây, LOITER 30 giây). B1 tự lập gói 8.3 s sau khi thấy hạ cánh: 17806 mẫu, 1.8 MB, SHA-256 `f42a3a8ce1ae4d24dc0f727fc15525f75af1f314b2f044d39605f5e8442c6c1e`; tải về đúng mã băm: có; kiểm niêm phong: đạt.

| Đo | Giá trị |
|---|---|
| Mở phát lại qua API, lần đầu (B1 đọc gói, kiểm mã băm, dựng dữ liệu) | 0.55 s (B1 dựng 345.4 ms) |
| Mở lại (đã có trong bộ nhớ) | 0.099 s |
| Mở trên trình duyệt, tới khi vẽ khung đầu | 256 ms |
| Khung phát lại | 18219 khung, 10 Hz; 391 khung trong khoảng mất dữ liệu được đánh dấu |
| Sự kiện trên trục thời gian | 7 |

Các bước trên trình duyệt:

- mở gói từ danh sách chuyến: đạt
- phát 10× trong 3 giây, khung tiến khoảng 300: đạt
- kéo thanh thời gian tới phút 11 (đường truyền suy giảm): đạt
- thấy khoảng mất dữ liệu ở phút 20: đạt
- tốc độ 0,1× tiến khoảng 10 khung trong 1 giây: đạt
- chụp ảnh: đạt

![Phát lại](../img/ops-replay.png)

## Báo cáo kết quả bay thử

B1 lập nháp 17.9 s sau hạ cánh từ đúng gói đã phát lại (có), 11 nhóm, 4 tuyên bố giới hạn phép đo; hạn ký 2026-12-03T19:31:11.238Z. Trưởng bộ phận viết và ký trên màn hình 26.2 s sau hạ cánh; PDF tải về đúng mã băm đã ký: có.

Số liệu B1 tính: bay 1811.3 s, 21.28 km, 100.0% thời gian trong vùng bình thường, đường truyền suy giảm 68.5 s, mất 1 lần, 3 khoảng mất dữ liệu > 2 s, 1 lệnh tới phương tiện, 2 cảnh báo.

Các bước trên trình duyệt:

- mở bản nháp từ danh sách: đạt
- ký khi chưa đánh dấu đã đọc bị chặn: đạt
- viết mục tiêu, kết luận, ghi chú; lưu nháp: đạt
- ký báo cáo: đạt
- tải PDF đã ký: đạt

![Báo cáo nháp](../img/ops-report.png)

## Trích xuất gói (AT-11)

| Người trích xuất | Mục đích | Bản | Trường cá nhân làm mờ | Người thao tác trong audit.json | Mã băm, gói gốc, từng tệp |
|---|---|---|---|---|---|
| Cơ quan quản lý | authority_request | redacted | 26 | ẩn-759a5d9e, ẩn-e28228de | đúng |
| Kiểm toán | audit | full | 0 | at5-duty_safety_officer-85e086, duty_safety_officer AT-5 (duty_safety_officer) | đúng |

Định dạng trong bản trích xuất: CSV (17806 dòng), Parquet, GeoJSON, KML, JSON, PDF: đủ. Cơ quan quản lý đòi bản đầy đủ: 403; thiếu mục đích: 422; tải gói gốc: 403. Thời hạn lưu chạy thử: nhóm chưa chốt hạn technical, security, không xoá gì.

## Tài khoản chỉ đọc (AT-12)

Khi chuyến đang bay, cơ quan quản lý đọc I-03 `/oversight/v1/snapshot` trong 54.3 ms: trạng thái airborne, tuổi dữ liệu 0.05 s, độ cao {'value': 124.39673154662665, 'reference': 'AMSL'}, vận tốc {'ground_speed': 12.0, 'track': 312.5, 'vertical_speed': 0.0}, 3 điểm dự đoán, khối block-1; khối đang kích hoạt block-1, block-2, block-3, block-4; GeoJSON có block, flight, projection; danh sách chuyến đã xếp lịch có chuyến này: có.

| Tài khoản | Thao tác ghi đã thử (từ hợp đồng OpenAPI) | Mã trả về | Không bị từ chối |
|---|---|---|---|
| regulator | 52 | 403: 52 | không có |
| auditor | 52 | 403: 52 | không có |

Đọc bằng tài khoản cơ quan quản lý: `/oversight/v1/snapshot` 200, `/oversight/v1/blocks` 200, `/oversight/v1/flights` 200, `/v1/records` 200, `/v1/reports` 200, `/v1/records/ff4b3165-5dd2-4301-8722-17b2a939ba58/replay` 200, `/v1/reports/c21ec991-1d55-484b-ac05-1cd1d1f1652e` 200, `/v1/data/catalog` 200.

Màn hình, tài khoản cơ quan quản lý:

- vùng trời: thấy khối và kế hoạch kích hoạt, không có nút lập, hiệp đồng, kích hoạt, đóng: đạt
- bản đồ trực tiếp: thấy cảnh báo, chuyến; không có nút dừng, xác nhận, đóng cảnh báo: đạt
- phát lại: mở được gói: đạt
- báo cáo đã ký: xem được 11 nhóm, không sửa, không ký: đạt

![Bản đồ trực tiếp, tài khoản cơ quan quản lý](../img/ops-live-regulator.png)
