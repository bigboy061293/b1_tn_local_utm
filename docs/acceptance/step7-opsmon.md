# Bước 7, giám sát vận hành: chạy thử trên bản sao số

Chạy 2026-12-02T23:59 → 2026-12-03T00:03 (UTC). B1 chạy trên bản sao số với tải của `tools/at_step4_twin.py` trong 240 s
(5 trạm RIS, telemetry qua HTTPS, MQTT, MAVLink). Prometheus 3.5 đọc `/metrics` mỗi 15 s bằng token, nạp
`deploy/monitoring/rules/b1-slo.yml`. Grafana 12.1 nạp sẵn bảng chỉ tiêu.

## Số đo (Prometheus, cửa sổ 10 phút)

| Chỉ tiêu Mục 8.1 | Mức | Đo được | Đạt |
|---|---|---|---|
| Độ trễ cảnh báo p95 | ≤2,0 s | 0,242 s (29,5 cảnh báo) | Có |
| Telemetry tới CSDL p95 | ≤1 s | 0,160 s; theo kênh: HTTPS 0,188, MQTT 0,070, MAVLink 0,049 | Có |
| Độ trễ dữ liệu giám sát p95 | ≤3 s | ADS-B 0,098 s, Remote ID 0,057, trạng thái trạm 0,244, thời tiết 0,243 | Có |
| Gián đoạn theo dõi trực tiếp | ≤30 s | Không có khoảng nào trên 30 s; p99 0,495 s | Có |
| Mất bản ghi | ≤0,1% | 3.492 mẫu telemetry nhận, 0 bị từ chối | Có |
| Lỗi máy chủ | | Chỉ có mã 200, 201, 202 | |

Không có cảnh báo hạ tầng nào bật trong lúc có tải. Lần đọc `/metrics` lâu nhất là 46 ms. Để đối chiếu, bộ nghe SSE riêng của
`at_step4_twin.py` đo độ trễ cảnh báo p95 là 286 ms, gần với số B1 tự đo (B1 đo tới lúc phát, bộ nghe đo tới lúc nhận).

![Bảng chỉ tiêu](../img/grafana-b1-slo.png)

Ô "Giám sát liên tục (30 ngày)" màu đỏ vì khi tải dừng, các trạm giả lập ngừng gửi và chuyển sang mức mất trạm trong lúc khối
vẫn kích hoạt. Đây là hành vi đúng: trạm thật gửi trạng thái liên tục. Ô "Mở phát lại p95" chưa có dữ liệu vì lần chạy không mở
phát lại.

## Lỗi tìm được nhờ chỉ số

Ngay lần chạy đầu, `b1_http_requests_total` có mã 500 ở `POST /ris/v1/stations/{station_id}/records`. Nguyên nhân: khi nhiều
trạm cùng gửi bản Remote ID đầu tiên của một chuyến, mỗi yêu cầu cùng tạo dòng đối chiếu Remote ID cho chuyến đó và yêu cầu
đến sau vấp khoá chính (`rid_reconciliation_pkey`). Bản ghi của trạm bị trả lỗi, trạm phải gửi lại.

Đã sửa: tạo dòng bằng `INSERT … ON CONFLICT DO NOTHING` rồi khoá dòng (`FOR UPDATE`) trước khi cộng. Kiểm thử mới
`test_rid_reconciliation_first_reports_from_many_stations_concurrently` cho 5 luồng gửi cùng lúc, 20 lượt; trước khi sửa thì
hỏng, sau khi sửa thì đạt. Lần chạy lại không còn mã 500.

## Kiểm thử

- `tests/test_opsmon.py`: kiểm tra sống và sẵn sàng, token đọc chỉ số, và chỉ số tăng đúng khi có telemetry, cảnh báo vượt trần,
  bản ghi ADS-B của trạm; nhãn đường dẫn không chứa mã chuyến.
- `promtool test rules deploy/monitoring/b1-slo.test.yml`: B1 mất, độ trễ cảnh báo cao, gián đoạn theo dõi, và cách tính
  khả dụng, giờ khai thác.
