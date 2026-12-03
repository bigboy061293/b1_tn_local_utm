# AT-13 Thay nhà cung cấp: chạy trên bản sao số

Chạy 2026-12-03T04:33:49+00:00 → 2026-12-03T04:35:09+00:00 (UTC) bằng `tools/at13_twin.py`. Số liệu đầy đủ ở `step8-at13.json`.

## Kết quả

| Phép thử | Số đo | Kết quả |
|---|---|---|
| Lớp quy tắc không đổi | So với `681958b`: 0 tệp lớp quy tắc đổi; tệp khác đổi: `b1/app.py` (chỗ lắp ghép), `b1/config.py` (cấu hình), `b1/records/storage.py` (mô-đun kho gói hồ sơ) | **ĐẠT** |
| Thay thành phần lưu trữ | `B1_RECORDS_STORE=file` (kho file, I-02 I-02-mock): 13 passed in 9.16s; `B1_RECORDS_STORE=pg` (kho pg, I-02 I-02-mock): 13 passed in 8.51s | **ĐẠT** |
| Thay mô-đun kết nối | `B1_I02_CONNECTOR=mock` (kho file, I-02 I-02-mock): 61 passed, 4 deselected in 28.26s; `B1_I02_CONNECTOR=manual` (kho file, I-02 manual): 61 passed, 4 deselected in 29.76s | **ĐẠT** |

## Thành phần đã thay

**Kho gói hồ sơ.** Kho mới `pg` (`b1/records/storage.py`, `PgStore`) giữ gói hồ sơ và báo cáo PDF đã ký trong bảng `records.object_blob`, chỉ ghi thêm (trigger chặn UPDATE, DELETE, TRUNCATE). Kho cũ `file` là thư mục cục bộ ghi một lần. Hai kho cùng hợp đồng `put/get/exists` (ghi một lần, không ghi đè), có kiểm thử chung `test_record_store_contract`. Dịch vụ hồ sơ, báo cáo, phát lại, quản lý dữ liệu không đổi dòng nào; chỉ thêm một tham số kết nối CSDL ở chỗ lắp ghép `b1/app.py`.

**Mô-đun I-02.** `mock` (dữ liệu giả lập) và `manual` (cán bộ đối chiếu tay khi chưa có API của Bộ Công an) chọn bằng `B1_I02_CONNECTOR`. Bỏ 4 bài `test_i02_mock_registration`, `test_i02_mock_rejections[…]` (kiểm chính dữ liệu giả lập) ở cả hai lượt.

| Lượt | Thành phần đang dùng | Bộ kiểm thử | Kết quả | Thời gian (s) |
|---|---|---|---|---|
| `B1_RECORDS_STORE=file` | kho file, I-02 I-02-mock | test_records.py, test_reports.py, test_datagov.py | 13 passed in 9.16s | 10.4 |
| `B1_RECORDS_STORE=pg` | kho pg, I-02 I-02-mock | test_records.py, test_reports.py, test_datagov.py | 13 passed in 8.51s | 9.3 |
| `B1_I02_CONNECTOR=mock` | kho file, I-02 I-02-mock | test_registry.py, test_scheduling.py, test_at01_block_incomplete.py | 61 passed, 4 deselected in 28.26s | 29.2 |
| `B1_I02_CONNECTOR=manual` | kho file, I-02 manual | test_registry.py, test_scheduling.py, test_at01_block_incomplete.py | 61 passed, 4 deselected in 29.76s | 30.8 |

## Giới hạn

- Đổi kho khi đã có dữ liệu cần chép các đối tượng cũ sang kho mới trước (mã băm SHA-256 trong `records.flight_record` dùng để kiểm sau khi chép). Chưa có lệnh chép tự động.
- Kho đối tượng có khoá WORM (S3 Object Lock) là kho thứ ba dự kiến khi chốt hạ tầng (D2); chưa làm vì cần thư viện boto3 và một máy chủ S3 để thử.
