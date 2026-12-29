# Giám sát vận hành (Mục 8.1)

B1 tự đo các chỉ tiêu Mục 8.1 và đưa ra dạng chỉ số Prometheus. Prometheus tính phân vị, tỷ lệ 30 ngày và phát cảnh báo hạ
tầng qua Alertmanager tới kỹ sư công nghệ thông tin. Grafana hiện bảng chỉ tiêu.

Cảnh báo an toàn bay (vượt trần, ra khỏi hành lang, mất liên lạc…) **không** đi qua đường này: chúng vẫn hiện trên màn hình
điều hành của B1 như cũ. Đường này chỉ báo khi chính hệ thống chậm, hỏng hoặc thiếu dữ liệu.

## Điểm cuối

| Điểm cuối | Dùng cho | Ghi chú |
|---|---|---|
| `GET /healthz` | Bộ cân bằng tải, Docker | Tiến trình còn chạy. Không đọc CSDL |
| `GET /readyz` | Bộ cân bằng tải, Prometheus | 200 khi sẵn sàng, 503 khi chưa. Kiểm CSDL, vòng kiểm giám sát chạy đều, kênh MQTT và MAVLink (nếu đã cấu hình), khoá ký |
| `GET /metrics` | Prometheus | Có `B1_METRICS_TOKEN` thì đòi `Authorization: Bearer <token>`; không có thì chỉ máy cục bộ đọc được |

Chỉ số không chứa dữ liệu cá nhân, mã chuyến hay mã khách. Đường dẫn HTTP được ghi theo mẫu
(`/telemetry/v1/flights/{flight_id}/samples`), không theo mã cụ thể. Nhãn `station` là mã trạm RIS (số lượng cố định).

## Chỉ tiêu và cách đo

| Chỉ tiêu Mục 8.1 | Mức | Chỉ số B1 | Quy tắc Prometheus | Cảnh báo |
|---|---|---|---|---|
| Khả dụng trong giờ khai thác | ≥99,5% | `b1_ready`, `b1_operating` (có khối đang kích hoạt), `up` | `b1:availability_operating:ratio_30d` | `B1AvailabilityBudget`, `B1Down`, `B1NotReady` |
| Giám sát liên tục | ≥99% thời gian hoạt động | `b1_surveillance_ok` (mọi trạm RIS có tín hiệu), `b1_station_level{station}` | `b1:surveillance_continuity:ratio_30d` | `B1SurveillanceContinuity`, `B1StationDown` |
| Gián đoạn theo dõi trực tiếp | ≤30 s | `b1_live_tracking_gap_seconds` (khoảng giữa hai mẫu của chuyến đang bay) | `b1:live_tracking_gaps_over_30s:5m` | `B1LiveTrackingGap` |
| Độ trễ dữ liệu giám sát | ≤3 s | `b1_surveillance_latency_seconds{stream}` (giờ tại trạm tới lúc B1 nhận) | `b1:surveillance_latency:p95_5m` | `B1SurveillanceLatencyHigh` |
| Độ trễ cảnh báo | ≤2,0 s ở p95 | `b1_alert_latency_seconds{kind,severity}` (giờ nguồn của mẫu gây cảnh báo tới lúc phát) | `b1:alert_latency:p95_5m` | `B1AlertLatencyHigh` |
| Telemetry tới CSDL | ≤1 s ở p95 | `b1_telemetry_ingest_latency_seconds{channel}` (giờ nguồn tới khi ghi xong) | `b1:telemetry_ingest_latency:p95_5m` | `B1TelemetryIngestSlow` |
| Mất bản ghi mỗi chuyến | ≤0,1% | `b1_telemetry_samples_total{result}`, `b1_station_records_total{result}` | `b1:telemetry_loss:ratio_1h`, `b1:station_loss:ratio_1h` | `B1RecordLossHigh` |
| Mở phát lại một chuyến | ≤60 s | `b1_replay_open_seconds` | `b1:replay_open:p95_1h` | `B1ReplaySlow` |
| Sao lưu (Mục 8.2) | | `b1_backup_problems`, `b1_backup_wal_age_seconds` | | `B1BackupProblem` |
| Lỗi máy chủ | | `b1_http_requests_total{route,status}` | `b1:http_5xx:ratio_5m` | `B1Http5xx` |

Ghi chú:

- **Giờ khai thác** là lúc có ít nhất một khối đang kích hoạt. Tỷ lệ 30 ngày chỉ tính phút trong giờ khai thác. Hai cảnh báo
  30 ngày chỉ bật khi đã có trên 24 giờ khai thác, để khỏi báo sai lúc mới chạy.
- **Mất bản ghi** ở B1 là mẫu bị từ chối (sai định dạng, ngoài chuyến). Mẫu trùng không tính là mất. Phần mất trên đường truyền
  (khách không gửi) được đo ở báo cáo chuyến (bước 5), vì B1 không biết mẫu nào chưa tới.
- **Tỷ lệ cảnh báo đúng** (≥95%, hằng tháng) cần người xác nhận từng cảnh báo, nên vẫn đo ở báo cáo tháng, không ở đây.
- **Trạng thái khối lên bản đồ** (≤5 s) và **Network Remote ID ≥1 Hz** đã được đo ở các bước nghiệm thu trước; không có chỉ số
  riêng.

## Triển khai (`deploy/monitoring/`)

- `docker-compose.monitoring.yml`: Prometheus 3.5, Alertmanager 0.28, Grafana 12.1, chạy cùng mạng với `b1-api`.
- `prometheus.yml`: đọc `/metrics` mỗi 15 s bằng token ở `/etc/prometheus/b1-metrics.token`. Đặt cùng giá trị cho
  `B1_METRICS_TOKEN` của B1. Token lấy từ hệ thống quản lý khoá (L9), không ghi vào kho mã.
- `rules/b1-slo.yml`: quy tắc ghi và cảnh báo. Kiểm bằng `promtool check rules deploy/monitoring/rules/b1-slo.yml` và
  `promtool test rules deploy/monitoring/b1-slo.test.yml`.
- `alertmanager.yml`: gửi thư cho nhóm trực công nghệ thông tin. Thay địa chỉ và máy chủ thư mẫu khi triển khai. Khi B1 mất
  hẳn (`B1Down`) thì cảnh báo chưa sẵn sàng và cảnh báo độ trễ bị nén lại.
- `grafana/`: nguồn dữ liệu và bảng `B1 – Chỉ tiêu vận hành (Mục 8.1)` được nạp sẵn.

Prometheus giữ dữ liệu 400 ngày (`--storage.tsdb.retention.time=400d`), đủ cho tỷ lệ 30 ngày và so sánh theo năm. Tối thiểu
phải giữ 35 ngày.

![Bảng chỉ tiêu trên bản sao số](img/grafana-b1-slo.png)

## Số yêu cầu cùng lúc và kết nối CSDL

`b1/gate.py` cho tối đa 12 yêu cầu dùng CSDL cùng lúc (4 cho hồ sơ và đặt lịch, 8 cho phần còn lại: telemetry, giám sát, lệnh); yêu cầu
đến thêm xếp hàng. Pool mở tối đa 60 kết nối (`POOL_CAPACITY`), đủ cho mọi kết nối lồng nhau, nên các yêu cầu không chờ vòng lẫn nhau. Đổi
số chỗ thì sức chứa tự đổi theo; giữ dưới `max_connections` của PostgreSQL (mặc định 100, dùng chung với Keycloak và sao lưu).
