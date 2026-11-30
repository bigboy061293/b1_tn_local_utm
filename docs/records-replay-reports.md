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

## Kiểm thử

- `tests/test_records.py`: nội dung và mã băm từng tệp, đọc được CSV, Parquet, GeoJSON, KML, PDF; phiên bản tăng; quyền;
  sửa dòng bị chặn; sửa tệp trong kho bị phát hiện; kho không ghi đè; tự lập sau hạ cánh, không lập trùng.
