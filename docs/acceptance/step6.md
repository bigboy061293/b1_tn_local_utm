# Nghiệm thu bước 6 trên bản sao số

Chạy 2026-11-30T19:04:25 → 2026-11-30T19:06:42 (UTC) trên `http://localhost:8011`, CSDL mới. Sinh bởi `tools/at_step6_twin.py`; số liệu đầy đủ trong `step6.json`.

| Hạng mục | Tiêu chí | Kết quả |
|---|---|---|
| AT-11 phát lại | Mở một chuyến ≤60 s; ≥10 Hz; đọc đúng gói có mã băm | Đạt |
| F-10 báo cáo kết quả bay thử | Nháp ≤1 giờ sau hạ cánh, 11 nhóm, có giới hạn phép đo, ký, PDF đúng mã băm | Đạt |

## Phát lại một chuyến 30 phút

Chuyến 30.4 phút, 17805 mẫu (10 Hz, có đoạn đường truyền suy giảm, khoảng mất dữ liệu 20 giây, LOITER 30 giây). B1 tự lập gói 8.3 s sau khi thấy hạ cánh: 17805 mẫu, 1.8 MB, SHA-256 `836c588af181b172c1c13954208a7f602e14be62de933f4d4a71f3ca6b01a13c`; tải về đúng mã băm: có; kiểm niêm phong: đạt.

| Đo | Giá trị |
|---|---|
| Mở phát lại qua API, lần đầu (B1 đọc gói, kiểm mã băm, dựng dữ liệu) | 0.442 s (B1 dựng 309.9 ms) |
| Mở lại (đã có trong bộ nhớ) | 0.08 s |
| Mở trên trình duyệt, tới khi vẽ khung đầu | 235 ms |
| Khung phát lại | 18211 khung, 10 Hz; 389 khung trong khoảng mất dữ liệu được đánh dấu |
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

B1 lập nháp 18.4 s sau hạ cánh từ đúng gói đã phát lại (có), 11 nhóm, 4 tuyên bố giới hạn phép đo; hạn ký 2026-12-03T19:06:16.156Z. Trưởng bộ phận viết và ký trên màn hình 26.0 s sau hạ cánh; PDF tải về đúng mã băm đã ký: có.

Số liệu B1 tính: bay 1810.5 s, 21.28 km, 100.0% thời gian trong vùng bình thường, đường truyền suy giảm 68.5 s, mất 1 lần, 3 khoảng mất dữ liệu > 2 s, 1 lệnh tới phương tiện, 2 cảnh báo.

Các bước trên trình duyệt:

- mở bản nháp từ danh sách: đạt
- ký khi chưa đánh dấu đã đọc bị chặn: đạt
- viết mục tiêu, kết luận, ghi chú; lưu nháp: đạt
- ký báo cáo: đạt
- tải PDF đã ký: đạt

![Báo cáo nháp](../img/ops-report.png)
