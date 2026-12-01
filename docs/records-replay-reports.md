# Hồ sơ chuyến bay, phát lại, báo cáo (bước 6)

Đặc tả B1 v0.1, Mục 4.6 và F-10: gói hồ sơ niêm phong SHA-256, phát lại ≥10 Hz, báo cáo kết quả bay thử.

## Gói hồ sơ chuyến bay (lớp L8)

Dịch vụ `b1/records`, schema `records`. Mỗi chuyến có một hoặc nhiều phiên bản gói; mỗi phiên bản là một tệp ZIP ở kho ghi
một lần (`B1_RECORDS_STORE=file`, thư mục `B1_RECORDS_DIR`), cộng một dòng trong `records.flight_record` giữ mã băm SHA-256 của
tệp, danh mục và chữ ký JWS ES256 của B1 trên (mã gói, chuyến, phiên bản, sha256). Trigger chặn sửa dòng; muốn lập lại thì
thêm phiên bản.

- **Tự lập:** khi chuyến ở trạng thái `landed` và không có mẫu mới trong `B1_RECORDS_SETTLE_S` giây (mặc định 60, để kịp
  nhận mẫu gửi bù). Cán bộ (Trưởng bộ phận, Cán bộ an toàn bay trực ban, Kỹ thuật viên bay thử) lập thêm phiên bản bằng
  `POST /v1/flights/{id}/records`.
- **Đọc:** `GET /v1/flights/{id}/records`, `GET /v1/records/{rid}`, `GET /v1/records/{rid}/download` (ZIP; B1 băm lại trước khi
  trả, kho bị sửa thì trả 409; mỗi lần tải ghi nhật ký), `GET /v1/records/{rid}/verify` (mã băm, chữ ký, từng tệp).
- **Thay kho:** dịch vụ chỉ dùng `put`, `get`, `exists` của `RecordStore` (`b1/records/storage.py`), nên thay thư mục bằng kho
  đối tượng có khoá WORM không phải sửa lớp xử lý (AT-13).

| Tệp | Nội dung | Nhóm dữ liệu |
|---|---|---|
| `manifest.json` | Định dạng `b1.flight-record/0.1`, chuyến, khoảng dữ liệu, số lượng, danh sách tệp kèm SHA-256, nguồn, giới hạn phép đo, phần chưa có | |
| `flight.json` | Chuyến, bản ghi cho phép cất cánh có chữ ký | kỹ thuật |
| `telemetry.csv`, `telemetry.parquet` | Mọi mẫu telemetry của chuyến, đủ ba nhãn thời gian | kỹ thuật |
| `track.geojson`, `track.kml` | Quỹ đạo (độ cao so với mực nước biển nếu có), điểm cất cánh, điểm cảnh báo và lệnh | kỹ thuật |
| `events.json` | Cảnh báo, lệnh tới phương tiện, lệnh dừng, báo cáo sự cố liên quan | an ninh |
| `surveillance.json` | Remote ID của UAS ID thu tại trạm, thời tiết, trạng thái trạm (±5 phút quanh chuyến), kết quả đối chiếu | kỹ thuật |
| `audit.json` | Nhật ký kiểm toán của chuyến, lệnh, lệnh dừng, sự cố, kèm mã băm chuỗi | cá nhân |
| `summary.pdf` | Trang tóm tắt, giới hạn phép đo, bảng mã băm | kỹ thuật |

Nhóm dữ liệu (cá nhân, kỹ thuật, an ninh, Mục 7.2) ghi cho từng tệp để bước quản lý dữ liệu áp thời hạn lưu và quyền.

**Chưa có:** video MP4/H.265 có mã thời gian (chưa có nguồn camera trạm); PDF chưa đạt PDF/A-3. Phông chữ có dấu cho PDF:
DejaVu Sans (`fonts-dejavu-core` trong Dockerfile).

## Phát lại (F-10, AT-11)

Phát lại đọc đúng một phiên bản gói (`GET /v1/records/{rid}/replay`, hoặc `GET /v1/flights/{id}/replay` cho phiên bản mới
nhất): B1 lấy tệp ZIP từ kho, kiểm mã băm, đọc `telemetry.parquet`, `events.json`, `surveillance.json` và trả dữ liệu dạng cột:

- Telemetry lấy mẫu lại đều 10 Hz (`series`, khung thứ i ở `t0` + i/10 giây): vị trí, độ cao so với mặt đất và mực nước biển,
  tốc độ ngang, đứng, hướng (nội suy vòng tròn), pin, HDOP, chỉ tiêu đường truyền điều khiển (trạng thái, RSSI, chất lượng),
  chế độ, động cơ. Số đo nội suy tuyến tính; chế độ, trạng thái giữ giá trị gần nhất trước đó.
- `gap`: khung nằm trong khoảng > 2 giây không có mẫu; giao diện tô xám và ghi "khoảng trống", không vẽ như có dữ liệu thật.
- Sự kiện trên cùng trục (`t_ms` từ `t0`): cảnh báo, các mốc của lệnh tới phương tiện (lập, xác nhận, bắt đầu thi hành, xong),
  lệnh dừng, sự cố; thời tiết và Remote ID thu tại trạm.
- `open_ms`: thời gian B1 mở gói và dựng dữ liệu. B1 giữ 8 gói gần nhất trong bộ nhớ. Trả nén gzip khi trình duyệt chấp nhận.

Màn hình `/ops/replay`: chọn chuyến (gói mới nhất của mỗi chuyến), bản đồ hành lang với quỹ đạo và điểm sự kiện, phát hoặc dừng,
tốc độ 0,1× đến 10×, thanh thời gian, số đọc tại khung hiện tại, biểu đồ độ cao, tốc độ, đường truyền có vạch sự kiện và vùng mất
dữ liệu, danh sách sự kiện bấm để nhảy tới, thời tiết tại trạm, giới hạn phép đo. Ghi rõ đang đọc gói nào, mã băm, thời gian mở.

Chưa có: video (chưa có nguồn camera).

## Kiểm thử

- `tests/test_records.py`: nội dung và mã băm từng tệp, đọc được CSV, Parquet, GeoJSON, KML, PDF; phiên bản tăng; quyền;
  sửa dòng bị chặn; sửa tệp trong kho bị phát hiện; kho không ghi đè; tự lập sau hạ cánh, không lập trùng; phát lại 10 Hz
  đúng số khung, đánh dấu khoảng mất dữ liệu, quyền.
- `tools/at_step6_twin.py` + `tools/at_step6_ui.js`: chuyến 30 phút 10 Hz trên bản sao số, đo thời gian lập gói, mở phát lại
  qua API và trình duyệt, thử các nút trên màn hình. Biên bản `docs/acceptance/step6.md`.
