# Nghiệm thu bước 7, phần AT-09 (suy giảm L1–L4) trên bản sao số

Chạy 2026-12-02T15:42:35 → 15:44:27 (UTC), CSDL mới. Sinh bởi `tools/at_step7_twin.py --ui`; số liệu đầy đủ trong `step7.json`.
Công cụ tự chạy B1 thành một tiến trình riêng (để giết và chạy lại khi thử L3), năm phần mềm tại trạm (`edge/agent.py`, mỗi trạm
có màn hình tối thiểu riêng) và một chuyến của bản sao số đang bay ở Khối 1, gửi telemetry 2 Hz. Cảm biến tại trạm giả lập ADS-B,
Remote ID của chuyến, thời tiết, giám sát phổ.

| Mức | Hành vi bắt buộc (Mục 8.4) | Kết quả |
|---|---|---|
| L1 RIS-3 chạy 4G/5G | Hạ video 4K xuống 1080p 2 Mbit/s; giữ dữ liệu an toàn 0,15 Mbit/s; bản đồ hiện trạng thái suy giảm | Đạt |
| L2 RIS-2 mất điện và đường truyền | Khoá xếp lịch chuyến mới qua chặng; cảnh báo chuyến đang bay | Đạt |
| L3 máy chủ trung tâm hỏng | Không xếp lịch mới; trạm vẫn ghi; màn hình tối thiểu lấy thẳng từ trạm | Đạt |
| L4 RIS-1 chạy bộ lưu điện | Tắt camera và giám sát phổ; giữ dữ liệu an toàn; lưu điện ≥2 giờ | Đạt phần phần mềm; ≥2 giờ đo ở thực địa |

Thứ tự cắt giảm trong chính sách gửi tới trạm luôn là video, dữ liệu phụ trợ, dữ liệu an toàn, với `safety.cut = false`.

## L1

| Đo | Giá trị |
|---|---|
| Từ lúc trạm đổi sang 4G/5G tới khi B1 hiện L1 | 0,77 s |
| Tới khi trạm áp xong chính sách của trung tâm (B1 thấy đúng phiên bản) | 2,77 s |
| Video trạm báo | 1080p, ≤2.000 kbit/s |
| Băng thông dữ liệu an toàn trạm đo (ADS-B, Remote ID, trạng thái, thời tiết) | 12,3 kbit/s, dưới mức giữ 150 kbit/s |
| Bản đồ trực tiếp | RIS-3 "L1 4G/5G", ghi "video 1080p" |

## L4

| Đo | Giá trị |
|---|---|
| Tới khi B1 hiện L4 / trạm áp xong chính sách | 0,80 s / 2,10 s |
| Camera, giám sát phổ | tắt; 3 bản ghi phổ bị bỏ tại trạm trong 6 giây thử |
| Dữ liệu an toàn | vẫn gửi (15 bản ghi ADS-B trong 6 giây thử) |
| Lưu điện còn 30 phút, chuyến còn khoảng 2 giờ: cảnh báo chuyến trong chặng tới màn hình vận hành | 1,53 s |
| Lưu điện báo 180 phút: hết cảnh báo | 1,54 s |

Lưu điện nuôi dữ liệu an toàn ≥2 giờ là cỡ phần cứng của trạm. Phần mềm báo số phút còn lại và cảnh báo khi không đủ; thời gian
thật đo ở lần thử thực địa.

## L2

| Đo | Giá trị |
|---|---|
| Từ lúc RIS-2 mất điện tới khi B1 hiện L2 | 4,33 s (ngưỡng mất tín hiệu `station_timeout_s` = 5 s tính từ bản trạng thái cuối) |
| Khối bị khoá | Khối 1, Khối 2 (các khối giáp RIS-2); hành lang ở mức L2 |
| Cảnh báo chuyến đang bay tới màn hình vận hành | 5,17 s sau khi mất điện |
| Yêu cầu xếp lịch qua Khối 2 trong lúc mất trạm | giữ lại, `STATION_DOWN`: "Mất trạm RIS-2 (L2): khoá xếp lịch chuyến mới qua chặng" |
| Trạm có lại điện: mở khoá / hết cảnh báo | 1,55 s / 0,29 s |
| Kỳ xếp lịch sau | yêu cầu được xếp |

![Bản đồ trực tiếp khi có trạm L1, L2, L4](../img/ops-live-degraded.png)

## L3

B1 bị giết (SIGKILL) trong 33,1 giây, rồi chạy lại.

| Đo | Giá trị |
|---|---|
| Xếp lịch trong lúc hỏng | không được (không có máy chủ trả lời) |
| Năm màn hình tối thiểu tại trạm | đều báo "không liên lạc được trung tâm", có vết ADS-B và Remote ID, khoảng 170 bản ghi chờ gửi bù |
| B1 chạy lại | 1,43 s |
| Trạm gửi bù xong | 0,45 s sau khi B1 chạy lại |
| Số bản ghi gửi bù, trạm gửi / B1 lưu | RIS-1 189/189, RIS-2 188/188, RIS-3 189/189, RIS-4 189/189, RIS-5 188/188 |
| Nhãn thời gian gốc (RIS-3, ADS-B) | 67 bản ghi ở trạm, 67 trong B1, trùng hoàn toàn |

Telemetry của chuyến gửi thẳng tới B1 nên mất trong lúc hỏng (66 lần gửi lỗi); phương tiện tự giữ nhật ký bay theo quy trình của khách.

![Màn hình tối thiểu tại trạm khi trung tâm hỏng](../img/edge-minimal-l3.png)

## Độ trễ trạm → B1

Từ giờ trạm tới giờ B1 nhận, ADS-B, 300 bản ghi trong 30 giây sau khôi phục: p50 61,6 ms, p95 105,0 ms. Đây là số trên cùng một
máy, chưa có đường truyền thật. Số đo độ trễ thực tế (tiêu chí bước 7) lấy ở lần thử thực địa 1 trạm RIS.
