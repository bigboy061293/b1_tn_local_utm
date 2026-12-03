# Bước 7, thử thực địa: kết quả ước tính

> **Đây là ước tính, chưa phải số đo.** Lập ngày 2026-12-03 từ số diễn tập trên bản sao số
> (`step7-field-rehearsal.md`), phân bổ độ trễ Mục 4.5 và thông số điển hình của thiết bị.
> **Sẽ thay bằng số đo thật** khi đội hiện trường chạy `docs/field-test-ris.md` tại một trạm RIS và gửi thư mục kết quả về
> (ngày chạy chưa chốt). Khi đó tệp này được giữ lại để so ước tính với thực tế, kết quả chính thức nằm ở
> `docs/acceptance/step7-field-<trạm>-<ngày>/bien-ban.md`.

## Tóm tắt

| Phép thử | Giới hạn | Ước tính tại trạm thật | Dự kiến | Rủi ro chính |
|---|---|---|---|---|
| FT-1 Kiểm thiết bị | 8/8 mục | 8/8 sau khi lắp đặt xong | Đạt | Đồng hồ chưa khoá, chứng chỉ hoặc token sai |
| FT-2 Bình thường | p95 ≤3 s; trạm im ≤5 s | Trạm → B1 p95 0,15–0,25 s; ADS-B nguồn → B1 p95 0,8–1,3 s; Remote ID 0,3–0,8 s; trạm im ≤2 s | Đạt | Ít tàu bay dân dụng nếu chạy sai giờ |
| FT-3 Mất cáp quang (L1) | áp chính sách ≤30 s; an toàn ≤0,15 Mbit/s; trạm im ≤5 s | B1 hiện L1 sau thời gian chuyển tuyến + ≤2 s; áp chính sách thêm ≤5 s; 4G trạm → B1 p95 0,3–0,6 s | Đạt có điều kiện | Bộ định tuyến chuyển sang 4G chậm (5–30 s); băng thông khi đông tàu bay |
| FT-4 Mất điện lưới (L4) | ≥2 h lưu điện | 1,6–2,2 h với bộ lưu điện 1500 VA thông thường; ≥3 h với ≥300 Wh danh định | Chưa chắc | Dung lượng ắc quy chưa chọn |
| FT-5 Mất trung tâm (L3) | gửi bù đủ, không thủng | 10 phút chặn: 3.000–18.000 bản ghi chờ, gửi bù xong trong 10 s–1 phút, không thủng | Đạt | Không đáng kể (lưu cục bộ 72 h) |
| FT-6 Bay thử Remote ID | ≥1 Hz; p95 ≤3 s | ≥1 Hz trong tầm thu; p95 0,3–0,8 s; mất bản tin khi ra rìa tầm thu | Đạt | Tầm thu thực tế thấp hơn công bố |

## Cơ sở từng ước tính

### FT-1

Diễn tập đạt 8/8. Hai mục hay vướng ở hiện trường:

- **Đồng hồ:** chrony qua NTP Internet thường lệch 1–10 ms, vượt giới hạn 1 ms. Cần nguồn PTP hoặc NTP nội bộ có GPS.
- **Chứng chỉ, token:** chứng chỉ trạm phải do CA trạm cấp, tài khoản máy phải có claim `station_id`.

### FT-2 (cáp quang)

| Chặng | Diễn tập | Ước tính | Cơ sở |
|---|---|---|---|
| Trạm → B1 | 0,10 s | 0,15–0,25 s | Cáp quang RTT 5–20 ms (Mục 4.5 cho ≤100 ms) + gom gói tại trạm ≤0,1 s + xử lý B1 |
| ADS-B nguồn → trạm | 0,65–0,70 s | 0,6–1,0 s | readsb `--write-json-every 0.5` + trạm đọc mỗi 0,5 s + `seen_pos` |
| Remote ID nguồn → trạm | 0,05 s | 0,2–0,6 s | Tuỳ cầu nối của nhà cung cấp có ghi `tSource` hay không |

Mọi luồng dự kiến dưới 3 s nhiều lần. Trạng thái trạm gửi mỗi 1 s, nên trạm im dự kiến ≤2 s.

### FT-3 (4G/5G)

- **Độ trễ trên 4G:** RTT 30–80 ms, dao động lớn hơn cáp quang (Mục 4.5 cho ≤300 ms). Trạm → B1 p95 dự kiến 0,3–0,6 s.
- **Thời gian chuyển tuyến:** phụ thuộc bộ định tuyến, thường 5–30 s. Trong lúc chuyển, trạm mất đường truyền, dữ liệu
  được giữ lại và gửi bù sau. Nếu quá 5 s, B1 sẽ hiện L2 thoáng qua và mục "trạm không im quá 5 s" không đạt.
  **Khuyến nghị:** bộ định tuyến hai đường WAN cùng hoạt động, hoặc chuyển tuyến ≤5 s.
- **Áp chính sách:** B1 hiện L1 sau chuyển tuyến + ≤2 s; trạm đọc chính sách mỗi 5 s và đọc ngay khi thấy đổi tuyến,
  nên áp chính sách dự kiến ≤10 s sau khi tuyến 4G lên, dưới giới hạn 30 s.
- **Băng thông dữ liệu an toàn:** khoảng 5,6 kbit/s cho mỗi tàu bay (2 bản ghi/s × ~350 byte). Khoảng 25 tàu bay cùng lúc
  đã gần 140 kbit/s, sát giới hạn 0,15 Mbit/s. Diễn tập có 1 tàu bay và 1 Remote ID nên chỉ 10,9 kbit/s.
  **Khuyến nghị nếu vượt:** hạ ADS-B xuống 1 Hz mỗi tàu bay khi L1, lọc theo cự ly và độ cao, nén gói.

### FT-4

Tải của đường dữ liệu an toàn (camera, giám sát phổ đã tắt):

| Thiết bị | Công suất |
|---|---|
| Máy tính trạm | 25–40 W |
| Bộ thu ADS-B, Remote ID, trạm khí tượng | 5–10 W |
| Bộ định tuyến, 4G/5G | 10–15 W |
| Bộ chuyển mạch | 10 W |
| Đồng hồ (PTP/GPS) | 5 W |
| **Tổng** | **60–80 W** |

Hai giờ cần 120–160 Wh dùng được. Bộ lưu điện 1500 VA thông thường có 2 × 12 V 9 Ah (216 Wh danh định, ~130 Wh dùng được
sau hao hụt bộ nghịch lưu và giới hạn xả), cho 1,6–2,2 h: **sát giới hạn**. Khuyến nghị ắc quy ≥300 Wh danh định hoặc bộ
lưu điện có ắc quy ngoài. Diễn tập ra 147 phút là số của pin giả lập, không dùng để kết luận.

### FT-5

Một trạm gửi khoảng 5–30 bản ghi/s tuỳ số tàu bay. Chặn 10 phút giữ 3.000–18.000 bản ghi, gửi bù theo lô 500 bản ghi,
dự kiến xong trong 10 s–1 phút trên cáp quang. Lưu cục bộ 72 h nên không thủng dữ liệu.

### FT-6

- **Tầm thu:** D4 yêu cầu ≥7,65 km, nhà sản xuất công bố 15 km. Phát Broadcast Remote ID của phương tiện (Bluetooth 4/5,
  Wi-Fi Beacon) thường chỉ thu ổn định 1–4 km tuỳ địa hình và độ cao bay. Trong tầm thu, tần suất dự kiến ≥1 Hz;
  ra rìa tầm thu sẽ có bản tin mất. Số lần mất chỉ ghi nhận, không làm phép thử không đạt.
- **Độ trễ:** nguồn → B1 p95 0,3–0,8 s.
- FT-6 cũng cho số đầu tiên để chốt D4 (bán kính thu dùng trong thiết kế).

## Độ trễ cảnh báo tới màn hình (AT-06, tham khảo)

Từ phân bổ Mục 4.5 và số đo bước 4: trạm → trung tâm 0,15–0,25 s + gộp vết, phát hiện xung đột, hiển thị (bước 4 đo trên
bản sao số) cho ước tính p95 khoảng 0,6–1,0 s trên cáp quang, 0,8–1,3 s trên 4G, dưới giới hạn 2,0 s. Đọc số thật trên
Grafana (`b1_alert_latency_seconds`) trong lúc chạy FT-2 và FT-6.

## Việc cần trước khi ra trạm

1. Chọn bộ lưu điện đủ ≥2 h cho tải 60–80 W.
2. Kiểm thời gian chuyển tuyến cáp quang → 4G của bộ định tuyến (≤5 s).
3. Nguồn đồng hồ PTP hoặc NTP nội bộ có GPS (lệch ≤1 ms).
4. Hẹn giờ FT-2 vào khung có tàu bay dân dụng; hẹn tổ bay cho FT-6.
