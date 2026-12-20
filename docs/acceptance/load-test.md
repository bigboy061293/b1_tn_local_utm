# Thử tải: số phương tiện bay cùng lúc gửi telemetry 5 Hz

Ngày 19/12/2026. Công cụ `tools/load_test.py`, kết quả gốc `load-test.json`.

**Máy thử:** 4 vCPU, 15 GB RAM. B1 một tiến trình (như ảnh Docker), PostgreSQL cùng máy, bộ phát tải cũng chạy trên máy này.
Kênh HTTPS I-07 gửi theo lô 1 giây (5 mẫu mỗi yêu cầu) như hợp đồng I-07. Ngưỡng: cảnh báo p95 ≤ 2 giây (bước 4).

| UAV cùng lúc | Mẫu/giây | Trả lời POST p95 | Cảnh báo p95 | Bản đồ trực tiếp | CPU tiến trình B1 | Kết quả |
|---|---|---|---|---|---|---|
| 10 | 50 | 0,19 s | 1,0 s | 5,2 lần/s | 23% | Đạt |
| 20 | 100 | 0,47 s | 1,2 s | 4,9 lần/s | 48% | Đạt |
| 40 | 200 | 0,76 s | 1,4 s | 3,2 lần/s | 90% | Đạt, bản đồ dưới 5 Hz |
| 60 | 297 | 1,65 s | 6,3 s | 1,9 lần/s | 116% | Không đạt |

Độ trễ cảnh báo tính từ giờ nguồn của mẫu, nên gồm cả tối đa 0,8 giây chờ đủ lô ở phía khách.

**Gửi từng mẫu một yêu cầu (5 yêu cầu/giây mỗi UAV):** 10 UAV đạt (cảnh báo p95 0,4 s), 20 UAV không đạt: B1 trả lời chậm
hơn 200 ms nên phía khách tụt lịch dần. Khách nên gửi theo lô 1 giây, hoặc dùng MQTT, MAVLink.

**Chỗ nghẽn:** một tiến trình Python. Hồ sơ CPU ở 20 UAV (gửi từng mẫu) cho thấy phần lớn thời gian chờ CSDL: mỗi yêu
cầu tra tài khoản, chuyến bay, khách hàng, kiểm kết nối (pre-ping) và rollback khi đóng phiên, mỗi việc một lượt hỏi CSDL.
Thêm vCPU không giúp nhiều nếu chưa sửa: nhớ đệm vài giây cho tài khoản, chuyến, khách; bỏ pre-ping; chạy nhiều tiến trình
nhận telemetry tách khỏi vòng giám sát.

**Ước tính cho VPS 8 vCPU, 16 GB:** khoảng 40 UAV cùng lúc như máy thử, vì nghẽn ở một tiến trình chứ không ở số lõi.
Chưa đo kênh MQTT, MAVLink.
