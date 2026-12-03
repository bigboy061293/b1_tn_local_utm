# AT-10 Bảo mật: chạy trên bản sao số

Chạy 2026-12-03T04:30:04+00:00 → 2026-12-03T04:30:13+00:00 (UTC) bằng `tools/at10_twin.py`. Số liệu đầy đủ ở `step8-at10.json`.

## Kết quả

| Tiêu chí (Đặc tả Mục 9) | Phép thử | Kết quả |
|---|---|---|
| Xác thực đa yếu tố chạy | 44 tuyến API đặc quyền, 52 lần gọi (vai trò có quyền, không MFA): 52/52 bị từ chối 403 và qua khi có MFA; 52 bản ghi từ chối trong nhật ký | **ĐẠT** |
| Xác thực đa yếu tố chạy | `B1_REQUIRE_MFA_ALL=true`: 12/12 vai trò không MFA bị từ chối cả thao tác chỉ đọc, có MFA thì vào được | **ĐẠT** |
| Nhật ký không sửa được | Tài khoản CSDL của ứng dụng: 7/7 thao tác sửa, xoá, tắt trigger bị CSDL từ chối; chủ sở hữu sửa bản ghi 33: chuỗi đứt đúng tại 33; ghi lại toàn bộ chuỗi: mốc đầu chuỗi đã công bố (seq 67) phát hiện | **ĐẠT** |
| Có biên bản đánh giá | Do đơn vị đánh giá độc lập lập. Hồ sơ chuẩn bị: `docs/security-assessment.md`, `step7-security.md` | **Chờ đơn vị đánh giá** |

## 1. MFA từng thao tác đặc quyền

B1 thứ nhất chạy như môi trường phát triển (`B1_REQUIRE_MFA_ALL=false`), để thấy riêng lớp kiểm MFA của từng quyền đặc quyền. Mỗi tuyến được gọi với đường dẫn ngẫu nhiên và thân rỗng: lần không MFA phải dừng ở 403 trước khi chạm dữ liệu; lần có MFA chỉ cần không bị chặn vì MFA (thường là 404 hoặc 422 vì dữ liệu giả).

| Quyền đặc quyền | Vai trò đã thử |
|---|---|
| `airspace.manage` | corridor_head |
| `alert.ack` | corridor_head, duty_safety_officer |
| `conformance.record` | corridor_head, flight_test_technician |
| `customer.manage` | corridor_head |
| `data.manage` | corridor_head, it_engineer |
| `duty.manage` | corridor_head |
| `flight.clear_takeoff` | corridor_head, duty_safety_officer |
| `mission.manage` | corridor_head |
| `registry.verify` | corridor_head |
| `report.sign` | corridor_head |
| `schedule.manage` | corridor_head |
| `stop.issue` | corridor_head, duty_safety_officer |
| `user.manage` | it_engineer |

Quyền đặc quyền chưa có tuyến API nào dùng: `portal.admin`.

Ngoài `require(...)` ở tuyến, một số quyền đặc quyền được kiểm trong thân hàm bằng `has()` (cùng quy tắc MFA). Phần đó có kiểm thử đơn vị, không nằm trong lượt quét này.

## 2. MFA mọi truy cập từ xa

| Vai trò | Không MFA | Có MFA |
|---|---|---|
| corridor_head | 403 | 200 |
| duty_safety_officer | 403 | 200 |
| radio_network_engineer | 403 | 200 |
| it_engineer | 403 | 200 |
| flight_test_technician | 403 | 200 |
| customer_operator | 403 | 200 |
| customer_training | 403 | 200 |
| regulator | 403 | 200 |
| low_altitude_coordination | 403 | 200 |
| auditor | 403 | 200 |
| province_portal | 403 | 200 |
| ris_station | 403 | 200 |

Khi vận hành, `B1_DEPLOYMENT=production` từ chối khởi động nếu `B1_REQUIRE_MFA_ALL` chưa bật (bước 7d).

## 3. Nhật ký không sửa được

Chủ sở hữu CSDL tạo lược đồ và cấp quyền (`python -m b1.admin db-setup --app-role b1_app_at10`). B1 chạy bằng tài khoản ứng dụng, chỉ được INSERT, SELECT trên `audit.audit_log`.

| Thao tác bằng tài khoản ứng dụng | Bị từ chối | Lỗi CSDL |
|---|---|---|
| UPDATE | có | permission denied for table audit_log |
| DELETE | có | permission denied for table audit_log |
| TRUNCATE | có | permission denied for table audit_log |
| DISABLE TRIGGER | có | must be owner of table audit_log |
| DROP TRIGGER | có | must be owner of relation audit_log |
| OWNER TO | có | must be owner of table audit_log |
| DROP TABLE | có | must be owner of table audit_log |

Kiểm quyền lúc khởi động (`check_db`): 0 mục nghiêm trọng. Nếu ứng dụng dùng tài khoản chủ sở hữu hoặc quản trị, `B1_DEPLOYMENT=production` từ chối khởi động.

Kẻ chiếm được tài khoản chủ sở hữu CSDL:

- Sửa bản ghi 33: `verify_chain` báo đứt tại 33.
- Tính lại mã băm cho cả chuỗi: chuỗi tự khớp (`ok=True`), nhưng bản ghi 67 không còn mang mã băm đã công bố `baeb48d27919995c…`: `GET /v1/audit/verify?anchor_seq=…&anchor_hash=…` trả `ok=False`.

Vì vậy mốc đầu chuỗi (`GET /v1/audit/anchor`, `python -m b1.admin audit-anchor`) cần được công bố định kỳ ra ngoài B1: in vào báo cáo tháng (việc 8c) và gửi cơ quan quản lý.

## Giới hạn

- MFA được giả lập bằng claim `amr` trong token ký bằng khoá phát triển. Với bên cấp danh tính thật, cần bật OTP hoặc khoá phần cứng và kiểm `amr` trong token thật.
- Biên bản đánh giá an ninh và kiểm thử xâm nhập (O6) do đơn vị độc lập làm trên hệ thống thật.
