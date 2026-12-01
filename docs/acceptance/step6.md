# Nghiệm thu bước 6 trên bản sao số

Chạy 2026-11-30T18:56:05 → 2026-11-30T18:58:26 (UTC) trên `http://localhost:8011`, CSDL mới. Sinh bởi `tools/at_step6_twin.py`; số liệu đầy đủ trong `step6.json`.

| Hạng mục | Tiêu chí | Kết quả |
|---|---|---|
| AT-11 phát lại | Mở một chuyến ≤60 s; ≥10 Hz; đọc đúng gói có mã băm | Đạt |

## Phát lại một chuyến 30 phút

Chuyến 30.4 phút, 17805 mẫu (10 Hz, có đoạn đường truyền suy giảm, khoảng mất dữ liệu 20 giây, LOITER 30 giây). B1 tự lập gói 12.4 s sau khi thấy hạ cánh: 17805 mẫu, 1.8 MB, SHA-256 `673ad00eea55aa8687e7b681e3e38030d6e621e8bf1a564f317511f19469ed38`; tải về đúng mã băm: có; kiểm niêm phong: đạt.

| Đo | Giá trị |
|---|---|
| Mở phát lại qua API, lần đầu (B1 đọc gói, kiểm mã băm, dựng dữ liệu) | 0.614 s (B1 dựng 477.6 ms) |
| Mở lại (đã có trong bộ nhớ) | 0.091 s |
| Mở trên trình duyệt, tới khi vẽ khung đầu | 237 ms |
| Khung phát lại | 18219 khung, 10 Hz; 397 khung trong khoảng mất dữ liệu được đánh dấu |
| Sự kiện trên trục thời gian | 7 |

Các bước trên trình duyệt:

- mở gói từ danh sách chuyến: đạt
- phát 10× trong 3 giây, khung tiến khoảng 300: đạt
- kéo thanh thời gian tới phút 11 (đường truyền suy giảm): đạt
- thấy khoảng mất dữ liệu ở phút 20: đạt
- tốc độ 0,1× tiến khoảng 10 khung trong 1 giây: đạt
- chụp ảnh: đạt

![Phát lại](../img/ops-replay.png)
