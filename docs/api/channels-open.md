# 6. Kênh không phải HTTP

## 6.1. MQTT 5 (I-07)

B1 nối vào hệ thống truyền bản tin (broker MQTT 5 trên TLS 1.3, chứng chỉ khách do hành lang cấp; cấu hình `B1_MQTT_URL`,
`B1_MQTT_CA_FILE`, `B1_MQTT_CERT_FILE`, `B1_MQTT_KEY_FILE`).

| Chủ đề | Chiều | QoS | Tải |
|---|---|---|---|
| `b1/v1/telemetry/{flightId}` | Khách → B1 | 1 | Một `TelemetrySample` hoặc `TelemetryBatch` (JSON, Phụ lục B.1) |
| `b1/v1/commands/{flightId}` | B1 → khách | 1 | `Command` (Phụ lục B.1). B1 gửi lại mỗi giây tới khi có xác nhận. Chỉ gửi cho chuyến đã gửi telemetry qua MQTT. |
| `b1/v1/commands/{flightId}/ack` | Khách → B1 | 1 | `CommandAck` (`commandId`, `result` = `accepted` / `rejected`, `detail`) |

Hợp đồng I-06 ghi kênh chính của trạm RIS là MQTT, chủ đề `b1/v1/ris/{stationId}/{stream}` với
`stream ∈ {adsb, rid, weather, spectrum, status}`. **Bản mã hiện tại** (phần mềm trạm `edge/` và dịch vụ `b1/`) gửi và nhận
dữ liệu trạm qua HTTPS `/ris/v1/...`; cầu MQTT cho I-06 chưa có.

## 6.2. MAVLink v2 trên UDP (I-07, kênh ưu tiên 1)

- B1 nghe UDP ở `B1_MAVLINK_UDP_HOST:B1_MAVLINK_UDP_PORT` (chỉ mở trong vùng mạng trung gian nhận telemetry).
- Một phương tiện là một `sysid`, gán vào chuyến bằng `POST /telemetry/v1/flights/{flight_id}/mavlink` (kèm khoá ký MAVLink v2
  32 byte nếu dùng). Có khoá thì B1 bỏ bản tin không ký, sai chữ ký, hoặc nhãn thời gian ký không tăng.
- B1 giải mã HEARTBEAT, SYS_STATUS, SYSTEM_TIME, GPS_RAW_INT, GLOBAL_POSITION_INT, VFR_HUD, BATTERY_STATUS và COMMAND_ACK
  (tự viết, không phụ thuộc pymavlink).
  Mỗi GLOBAL_POSITION_INT sinh một mẫu `TelemetrySample`; các trường khác lấy từ bản tin gần nhất.
- Lệnh xuống: B1 (sysid 250, compid 190) gửi COMMAND_LONG có ký tới địa chỉ UDP mới nhất của phương tiện:
  MAV_CMD_NAV_LAND (21) cho LAND, MAV_CMD_NAV_RETURN_TO_LAUNCH (20) cho RTL, MAV_CMD_DO_PAUSE_CONTINUE (193, param1 = 0)
  cho HOLD; `confirmation` tăng mỗi lần gửi lại. COMMAND_ACK với MAV_RESULT_ACCEPTED hoặc IN_PROGRESS là chấp nhận.

## 6.3. Luồng lệnh dừng qua nhiều kênh

Một lệnh (HOLD, RTL, LAND) từ thang dừng, nhiệm vụ, hoặc rào địa lý được gửi **song song** qua kênh telemetry khách đang dùng
(HTTPS long-poll, MQTT, hoặc MAVLink) và qua thiết bị Network Remote ID (I-10) của phương tiện. Xác nhận tới trước từ kênh
nào thì B1 ghi kênh đó (`ackChannel`); B1 vẫn kiểm thi hành qua telemetry (đổi chế độ, giảm độ cao hoặc tốc độ, hướng về
điểm cất cánh).

- Trạm điều khiển phải kiểm chữ ký và xác nhận trong 5 giây; B1 báo cán bộ trực khi quá 5 giây chưa xác nhận hoặc quá 30 giây
  chưa thấy thi hành **[giả định]** (ngưỡng AT-02 đang đề xuất, chờ phương án an toàn).
- Lệnh mới cho cùng chuyến thay lệnh cũ chưa xong (`superseded`). Lệnh hết hạn sau 10 phút.
- Thiết bị I-10 vẫn nhận lệnh tới khi lệnh đóng, kể cả khi trạm của khách đã xác nhận, để thiết bị cấu hình giám hộ
  (`guardian`) thi hành được nếu trạm xác nhận mà không làm.

# 7. Giá trị tạm thời và giả định chưa chốt

Các mục dưới đây đang chạy trong mã nhưng **chưa phải giá trị chính thức**. Bên tích hợp không nên coi là cố định.

## 7.1. Giao thức, hợp đồng

| Mục | Tình trạng | Chờ |
|---|---|---|
| I-10 giao thức thiết bị Network Remote ID | **[tạm]** của B1, nằm gọn trong `b1/netrid` để thay mà không sửa luồng lệnh | Phụ lục 07 (chưa công bố) |
| I-10 bản tin nhận dạng 1 Hz lên bản đồ; lệnh TERMINATE hai chữ ký | Chưa làm | Phụ lục 07, QB1–QB5 |
| I-01 hợp đồng cổng tỉnh | Bản nháp đề xuất 0.2.0; webhook B1 → cổng ký JWS chưa làm | Cổng tỉnh xác nhận định dạng hồ sơ, việc đẩy tệp giấy tờ |
| I-09 lịch và giờ bay đào tạo | Có trong hợp đồng, chưa triển khai; chưa chốt giờ bay tính theo cất – hạ cánh hay theo armed | Bộ phận đào tạo |
| I-02 tra cứu đăng ký phương tiện | Mô-đun giả lập hoặc đối chiếu thủ công | Bộ Công an công bố giao thức |
| I-03 phạm vi dữ liệu chia sẻ | Đang trả vị trí, vận tốc, quỹ đạo dự kiến, trạng thái khối | Bộ Quốc phòng, Bộ Công an |
| I-05 gửi gói kích hoạt khối | Xuất tệp (văn bản, GeoJSON, ED-269), gửi thủ công | Quy chế phối hợp với cơ quan điều hành bay |
| I-06, I-07 hợp đồng | Bản nháp 0.1.0 | Chốt cùng đối tác khi thử thực địa |
| Địa chỉ máy chủ | Tên giữ chỗ `api.b1.example.invalid` | D2 (hạ tầng) |
| Tích hợp hệ sinh thái UTM | Chạy với DSS, máy chủ cấp quyền thử cục bộ, http | DSS, máy chủ cấp quyền và tên miền thật có TLS; cấp scope cho B1 |
| Chữ ký của B1 | Chữ ký hệ thống ES256, chưa phải chữ ký số theo Luật Giao dịch điện tử | Chứng thư số của tổ chức chứng thực |
| Lược đồ phản hồi API lõi | Chưa khai báo chi tiết trong OpenAPI | Việc còn mở của đội phần mềm |

## 7.2. Tham số vận hành (đặt bằng biến môi trường `B1_*`)

| Tham số | Giá trị hiện tại | Ghi chú |
|---|---|---|
| Tầng độ cao khai thác của khối | 20–150 m so với mặt đất | **[giả định]**, D3 chưa chốt; đổi bằng `PATCH /v1/airspace/blocks/{id}/vertical` |
| Nửa bề rộng vùng bình thường / dự phòng quanh tim tuyến | 500 m / 750 m | **[tạm]**, D6 (demo) |
| Độ cao địa hình (một giá trị cho cả hành lang) | 25 m | **[tạm]**, chờ mô hình số độ cao sau khảo sát toàn tuyến |
| Độ cao geoid (EGM) | 0 m | **[tạm]**, cần giá trị thật trước khi khai thác |
| Ngưỡng xác nhận lệnh / thấy thi hành | 5 s / 30 s | **[giả định]** AT-02, chờ phương án an toàn |
| Hành động tự động khi vượt rào địa lý | LAND, cảnh báo trước 200 m | Giữ được vượt ranh ≤50 m khi tốc độ ≤ khoảng 18 m/s |
| Hạn ký báo cáo sự cố | 10 phút từ sự cố, nhắc trước 2 phút | Theo F-09 (05–10 phút) |
| Hạn ký báo cáo kết quả bay thử | 3 ngày làm việc (chưa trừ ngày lễ) | Mục 8.1: 3 ngày năm thứ nhất, 2 ngày từ năm thứ hai |
| Thời hạn lưu dữ liệu theo nhóm | Chưa đặt: không xoá gì | UBND tỉnh quyết; nhật ký truy vết luôn giữ ≥5 năm |
| Pin cảnh báo / nguy cấp | 25% / 15% | |
| Mất telemetry khi đang bay | 2 s | |
| Vết giám sát cũ / bỏ | 15 s / 30 s | |
| Lệch Remote ID so với telemetry | 100 m | |
| Gửi bù telemetry | 200 mẫu/giây, xô 600 | Vượt thì 429 |
| Đồng bộ thời gian NTP/PTP | Chưa chốt cấu hình hiện trường | Đội hiện trường |
| Kỳ xếp lịch tự động; khung bay | 16:00 hằng ngày; 4 khung 2 giờ bắt đầu 06:00, 08:30, 13:30, 16:00 | Khung bay là **[giả định]**; `POST /v1/scheduling/runs` chạy kỳ xếp lịch ngay |

## 7.3. Phân quyền chưa duyệt

Xem cuối Mục 3.3. Ngoài ra: 11 nhóm nội dung báo cáo kết quả bay thử là giả định của đội dự án.
