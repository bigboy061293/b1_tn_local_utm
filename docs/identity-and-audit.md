# Danh tính, vai trò và nhật ký truy vết (bước 2a)

Theo Đặc tả B1 v0.1: Mục 1.1 (vai trò), F-04 (cho phép cất cánh), F-12 (quản trị người dùng), Mục 6 (xác thực API),
AT-04. Mã: `b1/identity`, `b1/audit`, `b1/auth.py`.

## Đăng nhập

- B1 không tự giữ mật khẩu. Người dùng đăng nhập ở bên cấp danh tính OIDC; B1 chỉ kiểm token JWT (chữ ký theo
  JWKS, `iss`, `aud`, `exp`; thời hạn token ≤1 giờ do bên cấp đặt).
- Bên cấp danh tính đổi bằng cấu hình (`B1_OIDC_ISSUER`, `B1_JWKS_URL`): Keycloak (Apache 2.0) cho giai đoạn đầu,
  sau này I-08 của tỉnh nếu có OIDC.
- **Vai trò do B1 giữ**, không lấy từ token: mỗi tài khoản B1 gắn với đúng một cặp (`iss`, `sub`) và có các vai
  trò có thời hạn. Đổi bên cấp danh tính không đổi phân quyền.
- Tài khoản phải được kỹ sư CNTT cấp trước trong B1 (tạo trực tiếp, hoặc duyệt yêu cầu đăng ký, xem mục dưới); token hợp lệ
  mà chưa có tài khoản vẫn bị từ chối.
- Tài khoản khách hàng có `expires_at` theo đợt thử; quá hạn thì bị từ chối.
- **Xác thực đa yếu tố:** đọc claim `amr` (RFC 8176). Thao tác đặc quyền (đánh dấu MFA dưới đây) luôn đòi MFA.
  `B1_REQUIRE_MFA_ALL=true` đòi MFA cho mọi truy cập, bật khi B1 mở ra ngoài mạng vận hành.

## Đăng ký tài khoản

Mã: `b1/identity/registration.py`, kiểm thử `tests/test_registration.py`.

1. Người cần dùng B1 đăng nhập ở bên cấp danh tính, rồi gửi `POST /v1/registrations` với token đó: họ tên, thư điện tử và
   điện thoại (tuỳ chọn), đơn vị (`org_id` nếu đơn vị đã có trong B1, không thì ghi tên ở `org_note`), vai trò xin, lý do.
   Chưa cần tài khoản B1. Mỗi danh tính chỉ một yêu cầu đang chờ, tối đa 10 yêu cầu.
2. Gửi xong vẫn **chưa có quyền gì**. Người đăng ký xem trạng thái ở `GET /v1/registrations/mine`, tự rút ở
   `POST /v1/registrations/mine/{id}/withdraw`.
3. Kỹ sư CNTT (`user.manage`, có MFA) xem `GET /v1/registrations?status=pending`, rồi:
   - duyệt `POST /v1/registrations/{id}/approve` với **vai trò thật sự cấp** (có thể khác, ít hơn vai trò xin): B1 tạo
     tài khoản gắn với đúng cặp (`iss`, `sub`) của người gửi;
   - hoặc từ chối `POST /v1/registrations/{id}/reject` kèm lý do, người đăng ký đọc được lý do.
4. Người đăng ký đăng nhập lại là vào được với vai trò đã cấp.

Ràng buộc khi duyệt:

- Tài khoản máy (`province_portal`, `ris_station`) không xin và không cấp qua đăng ký; kỹ sư CNTT tạo trực tiếp.
- Vai trò khách hàng phải thuộc một đơn vị loại `customer`, có `expires_at` (hết hạn theo đợt thử) và không trộn với vai trò
  nội bộ. Người của đơn vị khách hàng chỉ nhận vai trò khách hàng.
- Danh tính đã có tài khoản B1 gọi các đường dẫn đăng ký thì bị 403 (đổi vai trò đi qua kỹ sư CNTT); vì vậy tài khoản chỉ đọc
  vẫn không ghi được gì (AT-12).
- Nhật ký: `identity.registration.submit`, `.withdraw`, `.approve`, `.reject`, kèm `identity.user.create` khi duyệt. Nhật ký
  không chép thư điện tử, điện thoại; hai trường này chỉ nằm trong yêu cầu, người xem được là kỹ sư CNTT.

Màn hình:

- **`/portal/register`** cho người đăng ký: đăng nhập, điền họ tên, đơn vị, vai trò xin, lý do; xem trạng thái, rút yêu cầu. Cổng
  khách hàng và trang vận hành tự đưa người đã đăng nhập mà chưa có tài khoản tới đây.
- **`/ops/accounts`** cho kỹ sư CNTT (cần MFA): tab "Chờ duyệt" (duyệt với vai trò đã chọn sẵn theo yêu cầu, chọn hoặc thêm đơn vị,
  hạn tài khoản; từ chối có lý do), "Đã xử lý", "Tài khoản". Danh sách đơn vị: `GET /v1/organizations`.

![Màn hình đăng ký](img/register-form.png)
![Duyệt yêu cầu](img/accounts-approve.png)

`GET /v1/users` liệt kê tài khoản và vai trò đang hiệu lực (lọc theo `status`, `org_id`), dùng để rà soát quyền định kỳ.

## Ma trận quyền

| Quyền | Trưởng bộ phận | Cán bộ ATB trực ban | KS vô tuyến, mạng | KS CNTT | KTV bay thử | KH khai thác | KH đào tạo | Cơ quan QL | BP điều phối | Kiểm toán | Cổng tỉnh (máy) |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `flight.clear_takeoff` (MFA) | ✓ | ✓ |  |  |  |  |  |  |  |  |  |
| `stop.issue` (MFA) | ✓ | ✓ |  |  |  |  |  |  |  |  |  |
| `schedule.manage` (MFA) | ✓ |  |  |  |  |  |  |  |  |  |  |
| `request.own` |  |  |  |  |  | ✓ | ✓ |  |  |  |  |
| `flight.read_all` | ✓ | ✓ | ✓ | ✓ | ✓ |  |  | ✓ | ✓ | ✓ |  |
| `portal.admin` (MFA) |  |  |  |  |  |  |  |  | ✓ |  |  |
| `user.manage` (MFA) |  |  |  | ✓ |  |  |  |  |  |  |  |
| `audit.read` |  |  |  | ✓ |  |  |  |  |  | ✓ |  |
| `customer.manage` (MFA) | ✓ |  |  |  |  |  |  |  |  |  |  |
| `registry.verify` (MFA) | ✓ |  |  |  |  |  |  |  |  |  |  |
| `conformance.record` (MFA) | ✓ |  |  |  | ✓ |  |  |  |  |  |  |
| `province.submit` |  |  |  |  |  |  |  |  |  |  | ✓ |
| `airspace.read` | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |  |
| `airspace.manage` (MFA) | ✓ |  |  |  |  |  |  |  |  |  |  |
| `duty.manage` (MFA) | ✓ |  |  |  |  |  |  |  |  |  |  |

Nguồn: `b1/identity/roles.py`. AT-04 kiểm dòng `flight.clear_takeoff` với mọi vai trò
(`tests/test_at04_takeoff_clearance.py`).

## Nhật ký truy vết

- Ghi: ai (tài khoản, vai trò lúc đó), làm gì, kết quả (`ok`, `denied`, `rejected`), khi nào (UTC, mili giây),
  từ đâu (IP), đối tượng, giá trị trước, giá trị sau.
- **Mọi lần bị từ chối đều được ghi**, kể cả token sai và tài khoản chưa cấp, trong giao dịch riêng nên không mất khi
  thao tác chính không xảy ra.
- **Nối chuỗi mã băm:** `hash = SHA-256(prev_hash ‖ bản ghi chuẩn hoá JSON)`, bản ghi đầu nối với 64 số 0. Ghi tuần tự
  bằng khoá tư vấn của PostgreSQL. `GET /v1/audit/verify` hoặc `python -m b1.admin verify-audit` chỉ ra bản ghi đầu
  tiên bị sửa.
- **Chỉ ghi thêm:** trigger CSDL chặn UPDATE, DELETE, TRUNCATE trên `audit.audit_log`.

## Việc còn mở

1. **"Khi trực"** (đã làm ở bước 3): Trưởng bộ phận chỉ cho phép cất cánh khi có ca trực đang hiệu lực
   (`/v1/duty/shifts`, thông số `B1_DUTY_REQUIRED_ROLES`). Cán bộ an toàn bay trực ban chưa bị đòi ca, vì vai trò đã là trực
   ban; thêm `duty_safety_officer` vào thông số nếu cần siết. Xem `docs/airspace-and-clearance.md`.
2. **Vận hành** (đã làm ở việc 8b): `python -m b1.admin db-setup --app-role <tài khoản>` chạy bằng chủ sở hữu, cấp cho
   tài khoản ứng dụng chỉ `INSERT, SELECT` trên `audit.audit_log`; ứng dụng đặt `B1_DB_MANAGE_SCHEMA=false`. B1 kiểm quyền
   này khi khởi động (`check_db`). Mốc đầu chuỗi: `GET /v1/audit/anchor` hoặc `python -m b1.admin audit-anchor`, kiểm lại
   bằng `GET /v1/audit/verify?anchor_seq=…&anchor_hash=…`; còn phải in vào báo cáo tháng (việc 8c).
3. **Lưu 5 năm:** phân vùng theo năm, chuyển phân vùng cũ sang kho lưu trữ; làm ở bước 6 cùng thời hạn lưu (F-11).
4. **Migration:** lược đồ đang tạo bằng `create_all`; chuyển sang Alembic khi lược đồ bước 2 ổn định.
