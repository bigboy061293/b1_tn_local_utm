# Bước 7, thử thực địa: diễn tập bộ công cụ trên bản sao số

Chạy 2026-12-03T03:42 → 03:50 (UTC) bằng `tools/field_rehearsal.py`. Số liệu đầy đủ ở `step7-field-rehearsal.json`.

Mục đích: chắc chắn bộ công cụ chạy đúng từ đầu tới cuối trước khi đội hiện trường mang ra trạm. Đây **không** phải số đo thực
tế: thiết bị là giả lập, đường truyền là máy cục bộ. Số đo thực tế chờ đội hiện trường chạy theo `docs/field-test-ris.md`.

## Cấu hình

Phần chạy thật giống hiện trường:

- phần mềm tại trạm (`python -m edge run`);
- cổng vào `deploy/ingress/` (TLS 1.3, chứng chỉ trạm ở cổng 9443);
- B1;
- `tools/field_test.py`.

Phần giả lập:

- readsb: tệp `aircraft.json` có một tàu bay, ghi mỗi 0,5 s;
- cầu nối Remote ID: gửi qua UDP 1 Hz; thời tiết mỗi 10 s;
- `chronyc`, `upsc`, `ip`: lệnh giả. Pin xả nhanh gấp đôi để FT-4 ngắn.

"Rút cáp quang" là đổi tuyến sang `wwan0`. "Ngắt điện" là đổi `upsc` sang `OB`. "Mất trung tâm" là dừng cổng vào.

## Kết quả

| Phép thử | Số đo chính | Kết quả |
|---|---|---|
| FT-1 Kiểm thiết bị | 8/8 mục đạt: đồng hồ lệch 180 ns, nối cổng vào TLS 1.3 kèm chứng chỉ trạm, UPS, ADS-B, đường truyền, ổ | Đạt |
| FT-2 Bình thường (2 phút) | Trạm → B1 p95: ADS-B 0,101 s, Remote ID 0,102 s, trạng thái 0,106 s. Nguồn → B1 p95: ADS-B 0,80 s, Remote ID 0,15 s. Trạm không im quá 1,01 s | Đạt |
| FT-3 Mất cáp quang (L1) | B1 hiện L1 sau 1,55 s; trạm áp chính sách sau 6,66 s; video 1080p; dữ liệu an toàn 10,9 kbit/s; về L0 sau 1,03 s | Đạt |
| FT-4 Mất điện lưới (L4, 3 phút) | B1 hiện L4 sau 3,58 s; camera, phổ tắt suốt thời gian chạy lưu điện; không lần nào mất trạm; ước tính lưu điện 147 phút | Đạt (ước tính) |
| FT-5 Mất trung tâm (1 phút) | Màn hình tối thiểu thấy mất trung tâm, giữ 246 bản ghi; gửi bù xong 1,0 s sau khi mở lại; B1 nhận 248 bản ghi gửi bù; không thủng dữ liệu theo giờ trạm | Đạt |
| FT-6 Remote ID | 131 bản tin, 1,0 Hz, không mất bản tin nào; nguồn → B1 p95 0,15 s | Đạt |

Biên bản do công cụ tự lập có cùng nội dung, đã mẫu hoá ở `tools/field_test.py report`.

Hai số đo cần đọc đúng:

- **ADS-B nguồn → trạm 0,65–0,70 s:** gần hết là thời gian chờ tệp `aircraft.json` được ghi lại và được đọc. Ở hiện trường, đặt
  readsb `--write-json-every 0.5` để giữ phần này dưới 1 s.
- **L1 áp chính sách 6,66 s:** trạm đọc chính sách mỗi 5 s, và đọc ngay khi tự thấy đổi đường truyền. Trạm thấy đổi đường truyền
  qua lần kiểm tuyến mỗi 1 s.

## Lỗi tìm được nhờ diễn tập

**Trạm không gửi chứng chỉ khi nối cổng vào mTLS.** Lần chạy đầu, FT-1 báo "HTTP 400" ở mục nối trung tâm. httpx 0.29 bỏ qua
tham số `cert=` kiểu cũ, nên trạm nối cổng 9443 mà không trình chứng chỉ, cổng vào từ chối đúng. Đã sửa: phần mềm tại trạm tạo
`ssl.SSLContext` (TLS 1.3, CA cổng vào, chứng chỉ trạm). Ở hiện trường, lỗi này sẽ làm trạm không gửi được gì lên trung tâm.

**Đếm nhầm mất bản tin Remote ID.** Lần chạy đầu đếm mọi khoảng giữa hai bản tin trên 1,0 s, nên dao động vài mili giây của
nguồn 1 Hz bị tính thành 130 lần mất. Đã đổi: chỉ tính khoảng trên 1,5 s, tức mất ít nhất một bản tin. Mục này chỉ ghi nhận,
không làm phép thử không đạt.

## Việc tiếp theo

Đội hiện trường chạy `docs/field-test-ris.md` ở một trạm thật:

- FT-2 ít nhất 30 phút, vào giờ có tàu bay dân dụng;
- FT-4 đủ 120 phút;
- FT-6 với một phương tiện có Broadcast Remote ID.

Gửi về thư mục kết quả để đưa vào `docs/acceptance/`. Khi đó bước 7 có số đo độ trễ thực tế theo Mục 10.2.
