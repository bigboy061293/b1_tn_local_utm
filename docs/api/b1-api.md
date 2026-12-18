---
title: "Tài liệu giao diện API hệ thống B1"
abstract-title: ""
subtitle: "UTM địa phương hành lang bay tầm thấp Tây Ninh"
date: "2026-12-05"
abstract: |
  | | |
  |---|---|
  | Phiên bản API | 0.2.0-dev (OpenAPI 3.1.0) |
  | Mã nguồn | `bigboy061293/b1_tn_local_utm`, commit `62d042d` |
  | Số endpoint | 163 |
  | Ngày phát hành | 2026-12-05 |
  | Trạng thái | Bản phát hành cho tích hợp thử; các mục **[tạm]**, **[giả định]** chưa chốt (Phần 7) |
---



# 1. Giới thiệu

## 1.1. Mục đích và phạm vi

Tài liệu này mô tả giao diện lập trình (API) của B1, hệ thống quản lý bay không người lái (UTM) địa phương cho hành lang bay
tầm thấp Tây Ninh. Tài liệu dành cho:

- đội phát triển các hệ thống nối vào B1 (cổng đăng ký bay của tỉnh, bộ chuyển đổi telemetry và trạm điều khiển của khách,
  máy tính tại trạm RIS, thiết bị Network Remote ID, USS khác trong hệ sinh thái UTM);
- cơ quan quản lý cần biết B1 cung cấp những gì qua API chỉ đọc;
- đội vận hành B1.

Toàn bộ danh sách điểm cuối, tham số và lược đồ thân yêu cầu trong Phần 5 và Phụ lục A được **sinh tự động** từ mã nguồn
(`tools/gen_api_docs.py` đọc ứng dụng FastAPI `b1.app` và hợp đồng OpenAPI trong thư mục `api/`), nên khớp với bản mã ghi ở
trang bìa. Các phần còn lại do đội dự án viết, đối chiếu với mã.

## 1.2. Nguồn

| Nguồn | Nội dung |
|---|---|
| `api/l6-core.openapi.json` | Hợp đồng OpenAPI 3.1 của dịch vụ B1 (lớp L6), xuất từ mã bằng `tools/export_openapi.py`. CI kiểm tệp này khớp với mã. |
| `api/i07-telemetry.openapi.yaml` | Hợp đồng I-07 (telemetry, lệnh xuống), bản nháp 0.1.0. B1 kiểm thân yêu cầu theo lược đồ trong tệp này. |
| `api/i06-ris-station.openapi.yaml` | Hợp đồng I-06 (trạm RIS), bản nháp 0.1.0. |
| `api/i10-netrid-device.openapi.yaml` | Hợp đồng I-10 (thiết bị Network Remote ID), giao thức tạm 0.1.0, chờ Phụ lục 07. |
| `api/i01-i09-province-training.openapi.yaml` | Hợp đồng I-01 (cổng tỉnh) và I-09 (bộ phận đào tạo), bản nháp đề xuất 0.2.0. |
| ASTM F3548-21, F3411-22a | Lược đồ của API USS (`/uss/v1`) và Network Remote ID (`/rid/v2`). B1 theo đúng lược đồ chuẩn nên tài liệu này chỉ ghi tên kiểu dữ liệu chuẩn. |
| Đặc tả tóm tắt B1 v0.1 | Mục 6 (danh sách giao diện I-01…I-10), Mục 1.1 (vai trò), Mục 8.3 (an ninh). |

## 1.3. Quy ước trình bày

- Thuật ngữ kỹ thuật giữ nguyên tiếng Anh: endpoint, token, scope, JWS, JWKS, long-poll, Server-Sent Events (SSE), v.v.
- Mục đánh dấu **[tạm]** là giá trị hoặc giao thức tạm thời, sẽ đổi khi văn bản liên quan được ban hành.
  Mục đánh dấu **[giả định]** là giả định của đội dự án chưa được cấp có thẩm quyền chốt. Tổng hợp ở Phần 7.
- Đường dẫn ghi tương đối so với gốc máy chủ B1. Địa chỉ máy chủ thật chưa chốt (D2), các hợp đồng nháp dùng tên giữ chỗ
  `api.b1.example.invalid`.

# 2. Tổng quan giao diện

## 2.1. Các nhóm API

B1 là một ứng dụng (modular monolith, Python + FastAPI + PostgreSQL). Mọi API HTTP do cùng một tiến trình phục vụ, chia theo
tiền tố đường dẫn:

| Tiền tố | Nhóm | Bên gọi | Xác thực |
|---|---|---|---|
| `/v1/...` | API lõi (L6): danh tính, đăng ký, xếp lịch, vùng trời, cho phép cất cánh, giám sát, thang dừng, hồ sơ, báo cáo, dữ liệu | Cổng khách hàng, màn hình vận hành, tài khoản chỉ đọc | OIDC bearer token + vai trò trong B1 |
| `/gateway/v1/...` | I-01 Cổng đăng ký bay của tỉnh | Tài khoản máy của cổng tỉnh | OIDC bearer, vai trò `province_portal` |
| `/telemetry/v1/...` | I-07 Telemetry và lệnh xuống qua HTTPS | Bộ chuyển đổi telemetry, trạm điều khiển của khách | OIDC bearer, vai trò khách hàng, scope `telemetry:write` |
| `/ris/v1/...` | I-06 Trạm RIS (gửi bù, thử nghiệm, chính sách cắt giảm) | Máy tính tại trạm RIS | OIDC bearer, vai trò `ris_station` (mTLS ở cổng vào) |
| `/netrid/v1/...` | I-10 Thiết bị Network Remote ID **[tạm]** | Thiết bị trên phương tiện | `Authorization: Device <JWS>` |
| `/oversight/v1/...` | I-03 API chỉ đọc cho cơ quan quản lý | Bộ Quốc phòng, Bộ Công an, cổng tỉnh | OIDC bearer, quyền `oversight.read` |
| `/uss/v1/...` | USS hành lang theo ASTM F3548 | USS khác qua InterUSS DSS | Token hệ sinh thái UTM, scope F3548 |
| `/rid/v2/uss/...` | Network Remote ID theo ASTM F3411-22a (B1 là Service Provider) | Display Provider | Token hệ sinh thái, scope `rid.display_provider` |
| `/flight_planning/v1`, `/rid/injection`, `/versioning` | API kiểm thử của InterUSS `uss_qualifier` | Bộ kiểm thử tuân thủ | Token hệ sinh thái, scope kiểm thử |
| `/healthz`, `/readyz`, `/metrics` | Giám sát vận hành | Bộ cân bằng tải, Prometheus | Không có, hoặc token Prometheus |

Ngoài API HTTP, B1 còn nhận và gửi qua MQTT 5 và MAVLink v2 (Phần 6). Các trang `/portal` và `/ops` là giao diện web, không
thuộc phạm vi tài liệu này.

## 2.2. Đối chiếu với danh sách giao diện I-01…I-10 (Đặc tả Mục 6)

| Mã | Đối tác | Chiều | Trạng thái trong B1 |
|---|---|---|---|
| I-01 | Cổng đăng ký bay và dữ liệu của tỉnh | Hai chiều | Chiều cổng → B1 chạy (`/gateway/v1/applications`). Chiều B1 → cổng (webhook ký JWS) **chưa làm**. Hợp đồng là bản nháp đề xuất, cần tỉnh xác nhận. |
| I-02 | Hệ thống đăng ký phương tiện của Bộ Công an | B1 đọc | Chưa có giao thức. Mô-đun kết nối `b1/connectors/i02.py` chạy với dữ liệu giả lập (`mock`) hoặc đối chiếu thủ công (`manual`). Không có API công khai. |
| I-03 | Hệ thống giám sát của Bộ Quốc phòng, Bộ Công an | B1 cung cấp | Chạy (`/oversight/v1`). Phạm vi dữ liệu chia sẻ chờ cơ quan có thẩm quyền chốt. |
| I-04 | Hệ thống quản lý bay quốc gia | Hai chiều | Phiên bản 2. Hiện B1 trao đổi ý định bay qua InterUSS DSS theo F3548 (`/uss/v1`). |
| I-05 | Cơ quan điều hành bay khu vực, tiếp cận Tân Sơn Nhất | B1 xuất | Chưa có quy chế phối hợp. B1 xuất gói kích hoạt khối (văn bản, GeoJSON, ED-269) ở `GET /v1/airspace/activations/{id}/package`. |
| I-06 | 5 trạm RIS | B1 nhận | Chạy. Kênh chính MQTT, HTTPS cho gửi bù và thử nghiệm. |
| I-07 | Bộ chuyển đổi telemetry, trạm điều khiển của khách | B1 nhận, lệnh xuống | Chạy trên ba kênh: MAVLink v2/UDP, MQTT 5, HTTPS. |
| I-08 | Định danh dùng chung của tỉnh | Hai chiều | B1 là OIDC resource server; đổi bên cấp danh tính bằng cấu hình. Đang dùng Keycloak cho phát triển. |
| I-09 | Bộ phận đào tạo | B1 cung cấp | Có trong hợp đồng nháp (`GET /v1/training/flights`), **chưa triển khai** trong mã. |
| I-10 | Thiết bị Network Remote ID trên phương tiện | Hai chiều | Kênh lệnh xuống chạy theo giao thức tạm **[tạm]** (`/netrid/v1`). Bản tin nhận dạng 1 Hz lên bản đồ và lệnh TERMINATE hai chữ ký chưa làm. |

# 3. Xác thực và phân quyền

## 3.1. Người dùng và tài khoản máy: OIDC bearer token

B1 là OIDC resource server. Mọi yêu cầu tới `/v1`, `/gateway/v1`, `/telemetry/v1`, `/ris/v1`, `/oversight/v1` gửi kèm

```
Authorization: Bearer <access token JWT>
```

B1 kiểm:

- chữ ký bằng JWKS của bên cấp danh tính (`B1_JWKS_URL`, hoặc tệp `B1_JWKS_FILE` khi phát triển), thuật toán RS256, ES256
  hoặc PS256;
- `iss` = `B1_OIDC_ISSUER` (mặc định `https://idp.b1.local/realms/b1`), `aud` = `B1_OIDC_AUDIENCE` (mặc định `b1-api`);
- bắt buộc có `exp`, `iat`, `sub`, `iss`, `aud`; cho lệch đồng hồ 30 giây;
- cặp (`iss`, `sub`) phải là tài khoản đã được cấp trong B1, đang hoạt động và chưa hết hạn. B1 không tự tạo tài khoản.

**Vai trò lấy từ CSDL của B1, không tin vai trò trong token**, nên đổi bên cấp danh tính (ví dụ sang I-08 của tỉnh) không
đổi phân quyền. Vai trò có thời hạn hiệu lực (`valid_from`, `valid_to`).

**Xác thực đa yếu tố (MFA).** B1 đọc claim `amr` (RFC 8176). Thao tác đặc quyền (bảng 3.3) luôn đòi MFA. Khi bật
`B1_REQUIRE_MFA_ALL`, mọi truy cập đều đòi MFA (dùng khi B1 mở ra ngoài mạng vận hành).

**Ký điện tử khi đăng nhập lại.** Cho phép cất cánh và ký báo cáo sự cố đòi người ký đăng nhập lại trong 10 phút
(claim `auth_time`, `B1_SIGNATURE_MAX_AUTH_AGE_S` = 600).

**Cổng khách hàng** (trình duyệt) đăng nhập theo OIDC Authorization Code + PKCE với client công khai `b1-portal`.

Mọi lần bị từ chối (thiếu token, token sai, không có quyền, thiếu MFA) đều được ghi vào nhật ký truy vết.

## 3.2. Vai trò

| Vai trò (mã) | Tên |
|---|---|
| `corridor_head` | Trưởng bộ phận quản lý hành lang bay |
| `duty_safety_officer` | Cán bộ an toàn bay trực ban |
| `radio_network_engineer` | Kỹ sư vô tuyến và mạng |
| `it_engineer` | Kỹ sư công nghệ thông tin |
| `flight_test_technician` | Kỹ thuật viên bay thử |
| `customer_operator` | Khách hàng: nhà khai thác bay |
| `customer_training` | Khách hàng: bộ phận đào tạo |
| `regulator` | Bộ Quốc phòng, Bộ Công an, Ban công tác liên ngành (chỉ đọc) |
| `low_altitude_coordination` | Bộ phận điều phối bay tầm thấp |
| `auditor` | Kiểm toán |
| `province_portal` | Tài khoản máy của cổng đăng ký bay tỉnh (I-01) |
| `ris_station` | Tài khoản máy của máy tính tại trạm RIS (I-06) |

## 3.3. Quyền và vai trò được cấp

Mỗi endpoint trong Phần 5 ghi quyền cần có. Người gọi cần **ít nhất một** trong các quyền ghi ở endpoint. Bảng dưới sinh từ
`b1/identity/roles.py`.

| Quyền | Nội dung | Vai trò được cấp | MFA |
|--------------|--------------------|--------------------|-----|
| `flight.clear_takeoff` | F-04, AT-04 | Trưởng bộ phận, Cán bộ an toàn bay trực ban | bắt buộc |
| `stop.issue` | F-07 | Trưởng bộ phận, Cán bộ an toàn bay trực ban | bắt buộc |
| `schedule.manage` | F-02: xếp lịch, điều phối | Trưởng bộ phận | bắt buộc |
| `request.own` | khách hàng: đặt lịch, xem chuyến của mình | Khách hàng (khai thác), Khách hàng (đào tạo) |  |
| `flight.read_all` |  | Trưởng bộ phận, Cán bộ an toàn bay trực ban, Kỹ sư vô tuyến và mạng, Kỹ sư CNTT, Kỹ thuật viên bay thử, Cơ quan quản lý, Điều phối bay tầm thấp, Kiểm toán |  |
| `portal.admin` | quản trị cổng đăng ký bay và dữ liệu, không sửa dữ liệu bay | Điều phối bay tầm thấp | bắt buộc |
| `user.manage` |  | Kỹ sư CNTT | bắt buộc |
| `audit.read` |  | Kỹ sư CNTT, Kiểm toán |  |
| `customer.manage` | lập hồ sơ khách hàng, đặt hạng | Trưởng bộ phận | bắt buộc |
| `registry.verify` | xác nhận giấy tờ, thiết bị quản lý hoạt động bay | Trưởng bộ phận | bắt buộc |
| `conformance.record` | ghi kết quả CT-1…8 | Trưởng bộ phận, Kỹ thuật viên bay thử | bắt buộc |
| `province.submit` | I-01: cổng tỉnh gửi hồ sơ | Cổng tỉnh (máy) |  |
| `airspace.read` | F-03: xem trạng thái khối, ràng buộc, rào địa lý | Trưởng bộ phận, Cán bộ an toàn bay trực ban, Kỹ sư vô tuyến và mạng, Kỹ sư CNTT, Kỹ thuật viên bay thử, Khách hàng (khai thác), Khách hàng (đào tạo), Cơ quan quản lý, Điều phối bay tầm thấp, Kiểm toán |  |
| `airspace.manage` | F-03: lập kế hoạch kích hoạt, ghi hiệp đồng, kích hoạt, đóng khối | Trưởng bộ phận | bắt buộc |
| `duty.manage` | lịch trực của Trưởng bộ phận và Cán bộ an toàn bay trực ban | Trưởng bộ phận | bắt buộc |
| `station.submit` | I-06: trạm RIS gửi bản ghi | Trạm RIS (máy) |  |
| `alert.ack` | F-06: xác nhận, đóng cảnh báo | Trưởng bộ phận, Cán bộ an toàn bay trực ban | bắt buộc |
| `mission.manage` | F-08: kích hoạt, kết thúc chế độ phục vụ nhiệm vụ an ninh – quốc phòng | Trưởng bộ phận | bắt buộc |
| `record.manage` | F-10: lập gói hồ sơ chuyến bay (gói bằng chứng) | Trưởng bộ phận, Cán bộ an toàn bay trực ban, Kỹ thuật viên bay thử |  |
| `report.edit` | F-10: viết phần văn bản của báo cáo kết quả bay thử | Trưởng bộ phận, Kỹ thuật viên bay thử |  |
| `report.sign` | F-10: ký báo cáo kết quả bay thử | Trưởng bộ phận | bắt buộc |
| `data.manage` | F-11: áp thời hạn lưu, xem tình trạng kho | Trưởng bộ phận, Kỹ sư CNTT | bắt buộc |
| `data.personal_read` | F-11: tải gói gốc, trích xuất bản đầy đủ (không làm mờ) | Trưởng bộ phận, Kiểm toán |  |
| `oversight.read` | I-03: API chỉ đọc cho tỉnh và cơ quan quản lý | Trưởng bộ phận, Cán bộ an toàn bay trực ban, Kỹ sư vô tuyến và mạng, Kỹ sư CNTT, Kỹ thuật viên bay thử, Cơ quan quản lý, Điều phối bay tầm thấp, Kiểm toán, Cổng tỉnh (máy) |  |

Một số phân quyền là **[giả định]** của đội dự án chưa được duyệt: Bộ Quốc phòng, Bộ Công an chỉ đọc và Trưởng bộ phận
kích hoạt nhiệm vụ theo văn bản yêu cầu; kỹ thuật viên bay thử viết, Trưởng bộ phận ký báo cáo kết quả bay thử;
`data.personal_read` cho Trưởng bộ phận và Kiểm toán; `data.manage` cho Trưởng bộ phận và Kỹ sư công nghệ thông tin.
Đã chốt (anh Vũ, 2026-11-28): chỉ Trưởng bộ phận lập, duyệt hồ sơ khách hàng và xác nhận giấy tờ.

Ngoài quyền theo vai trò, một số thao tác có điều kiện nghiệp vụ: cho phép cất cánh và ra lệnh dừng đòi người gọi đang
có ca trực hiệu lực; khách hàng chỉ thấy và thao tác trên dữ liệu của chính mình (quyền `request.own`).

## 3.4. USS khác: token hệ sinh thái UTM

API `/uss/v1`, `/rid/v2/uss`, và các API kiểm thử InterUSS dùng token do máy chủ cấp quyền của hệ sinh thái UTM cấp (không phải
OIDC của tỉnh):

- chữ ký kiểm bằng `B1_USS_JWKS_URL` hoặc `B1_USS_PUBLIC_KEY_FILE`; `aud` là tên máy của B1 (`B1_USS_AUDIENCES`, mặc định
  lấy từ `B1_USS_BASE_URL`); `iss` kiểm khi đặt `B1_USS_TOKEN_ISSUER`;
- claim `scope` phải chứa ít nhất một scope ghi ở endpoint (Phần 5);
- khi API USS chưa bật hoặc chưa cấu hình khoá, mọi yêu cầu bị từ chối 401.

Chiều ngược lại, B1 gọi DSS và USS khác bằng token xin với các scope `utm.strategic_coordination`,
`utm.conformance_monitoring_sa`, `rid.service_provider`, `rid.display_provider`. Khi vận hành, máy chủ cấp quyền của hệ sinh
thái phải cấp các scope này cho B1, và mọi kết nối phải dùng TLS (môi trường thử hiện chạy http nên NET0220 chưa qua).

## 3.5. Thiết bị Network Remote ID: chữ ký thiết bị [tạm]

Mỗi yêu cầu tới `/netrid/v1/devices/{device_id}/...` gửi `Authorization: Device <JWS>`, ký ES256 bằng khoá riêng của thiết
bị (khoá công khai EC P-256 đã đăng ký qua `POST /v1/netrid/devices`). Claims:

| Claim | Ý nghĩa |
|---|---|
| `sub` | Số sê-ri thiết bị, phải trùng `device_id` trong đường dẫn |
| `iat` | Giây Unix; lệch quá 30 giây so với B1 bị từ chối |
| `jti` | Giá trị ngẫu nhiên, mỗi yêu cầu một giá trị; dùng lại bị từ chối |
| `htm` | Phương thức HTTP |
| `htu` | Đường dẫn, không gồm chuỗi truy vấn |
| `bsha` | SHA-256 base64url không đệm của thân yêu cầu (thân rỗng thì băm chuỗi rỗng) |

B1 trả 401 kèm `WWW-Authenticate: Device` khi chữ ký sai, thiết bị chưa duyệt hoặc đã thu hồi, `iat` lệch, `jti` dùng lại,
hoặc yêu cầu không khớp `htm`, `htu`, `bsha`.

## 3.6. Giám sát vận hành

`/healthz` và `/readyz` không cần xác thực. `/metrics` đòi `Authorization: Bearer <B1_METRICS_TOKEN>` khi đặt token;
không đặt thì chỉ máy cục bộ đọc được. Chỉ số không chứa dữ liệu cá nhân hay mã chuyến.

## 3.7. Kênh truyền

Khi vận hành, B1 nằm sau cổng vào TLS (nginx). I-06 và I-07 theo hợp đồng còn đòi mTLS với chứng chỉ do hành lang cấp
(CT-6); cổng vào gắn thông tin chứng chỉ vào tiêu đề `X-B1-TLS-*`, `X-B1-Client-*` và B1 chỉ tin các tiêu đề này khi đến từ
cổng vào đã khai báo. Ở chế độ `production`, B1 không khởi động khi còn mục kiểm an ninh mức nghiêm trọng
(`python -m b1.admin security-check`) và gửi tiêu đề HSTS.

# 4. Quy ước chung

## 4.1. Định dạng

- Thân yêu cầu và phản hồi là JSON UTF-8 (`application/json`), trừ các endpoint tải tệp (ZIP gói hồ sơ, PDF báo cáo,
  GeoJSON), luồng SSE (`text/event-stream`) và `/metrics` (`text/plain`).
- Định danh là UUID (chuỗi). Thời điểm theo ISO 8601 có múi giờ, B1 trả giờ UTC. "Ngày" trong xếp lịch và lập kế hoạch kích
  hoạt tính theo giờ Việt Nam (UTC+7).
- Đơn vị SI: mét, mét/giây, độ (WGS-84). Độ cao trong telemetry ghi rõ hệ quy chiếu (xem lược đồ `TelemetrySample`).
- Trường tên theo `snake_case` trong API lõi; hợp đồng I-01, I-06, I-07, I-10 dùng `camelCase` như trong tệp YAML.
- **Lược đồ phản hồi:** phần lớn endpoint của API lõi trả đối tượng JSON chưa khai báo lược đồ chi tiết trong OpenAPI
  (FastAPI ghi là `object`). Lược đồ phản hồi chi tiết có trong các hợp đồng I-0x (Phụ lục B) và trong ASTM F3548/F3411 cho
  API USS, RID. Bổ sung lược đồ phản hồi cho API lõi là việc còn mở.

## 4.2. Mã trạng thái và lỗi

| Mã | Khi nào |
|---|---|
| 200, 201, 202, 204 | Thành công. 202 dùng khi B1 nhận dữ liệu để xử lý tiếp (telemetry, bản ghi trạm). |
| 400 | Yêu cầu sai nghiệp vụ (ví dụ tham số không hợp lệ cho trạng thái hiện tại). |
| 401 | Thiếu token, token không hợp lệ, chữ ký thiết bị sai. |
| 403 | Tài khoản chưa cấp hoặc bị khoá; vai trò không có quyền; thao tác đặc quyền thiếu MFA; khách hàng truy cập dữ liệu của người khác. |
| 404 | Không có đối tượng. |
| 409 | Xung đột trạng thái: chưa đủ điều kiện cho phép cất cánh, chưa đăng nhập lại trong 10 phút trước khi ký, khối đang kích hoạt, gửi trùng, v.v. |
| 412 | API USS, RID: không thao tác được với DSS hoặc bên hiển thị (tạo, xoá ISA), hoặc chưa có telemetry để trả cho USS khác. |
| 422 | Thân yêu cầu sai lược đồ (FastAPI trả `HTTPValidationError`, liệt kê từng trường sai) hoặc sai nghiệp vụ ở mức dữ liệu. |
| 429 | Gửi bù telemetry vượt hạn mức của chuyến (200 mẫu/giây, xô 600 mẫu); kèm `Retry-After`. |
| 503 | B1 chưa sẵn sàng (`/readyz`) hoặc dịch vụ phụ thuộc chưa có. |

Thân lỗi có dạng `{"detail": ...}`. `detail` thường là chuỗi tiếng Việt mô tả lý do; một số lỗi trả đối tượng có cấu trúc,
ví dụ cho phép cất cánh thất bại:

```json
{"detail": {"message": "chưa đủ điều kiện cho phép cất cánh",
            "failed": ["..."], "preconditions": {"...": "..."}}}
```

Lỗi của API USS, RID theo dạng lỗi của ASTM F3548, F3411. Lỗi của cổng tỉnh có mã nghiệp vụ, ví dụ `CUSTOMER_UNKNOWN` khi
khách hàng chưa được lập hồ sơ (B1 không tự tạo khách, anh Vũ chốt 2026-11-28).

## 4.3. Nhật ký truy vết

Mọi thao tác ghi và mọi lần từ chối truy cập đều ghi vào nhật ký truy vết có chuỗi mã băm (`/v1/audit`), giữ tối thiểu 5 năm.
Mã băm đầu chuỗi (`GET /v1/audit/anchor`) được công bố ra ngoài B1 để kiểm nhật ký không bị sửa (`GET /v1/audit/verify`).

## 4.4. Luồng thời gian thực và hỏi vòng dài

- **SSE:** `GET /v1/airspace/stream` (trạng thái vùng trời) và `GET /v1/live/stream` (bản đồ trực tiếp, sự kiện `alert`).
  Trình duyệt đọc bằng `fetch` để gửi kèm tiêu đề `Authorization`.
- **Long-poll:** `GET /telemetry/v1/flights/{id}/commands?after=&wait=` và
  `GET /netrid/v1/devices/{id}/interventions?after=&wait=`: `wait` > 0 thì B1 giữ yêu cầu tới khi có lệnh mới hoặc hết giờ.
- **Idempotency:** cổng tỉnh gửi lại cùng `externalRef` nhận lại kết quả cũ; telemetry gửi bù khử trùng theo
  (`flightId`, `uasId`, `timeSource`); thiết bị khử trùng lệnh theo `commandId`.

## 4.5. Chữ ký JWS của B1

B1 có một khoá ký ES256 (P-256). Khoá công khai công bố ở `GET /v1/signing-keys` (JWKS, `kid` là JWK thumbprint SHA-256).
Khi vận hành, khoá nằm trong HSM hoặc kho bí mật và quay vòng theo quy chế an ninh thông tin; ở chế độ `production` B1
không tự tạo khoá. Đây là chữ ký của hệ thống, gắn với người ký qua danh tính đã xác thực đa yếu tố, **chưa phải chữ ký số
theo Luật Giao dịch điện tử** (cần chứng thư số của tổ chức cung cấp dịch vụ chứng thực).

| Đối tượng | Claim `typ` | Claims chính | Nơi có |
|---|---|---|---|
| Bản ghi cho phép cất cánh | (không có) | `iss`=`b1`, `iat`, `sha256`, `record` | `GET /v1/flights/{id}/clearance` |
| Báo cáo sự cố | (không có) | `iss`, `iat`, `sha256`, `record` | `GET /v1/incidents/{id}` |
| Lệnh xuống (I-07) | `b1.command` | `id`, `flight_id`, `uas_id`, `command`, `reason`, `issued_at`, `expires_at` | trường `signature` của `Command` |
| Bản tin can thiệp (I-10) | `b1.i10.intervention` | `aud`=sê-ri thiết bị, `seq`, `iat`, `exp`=`iat`+30 s, `command{...}` | `GET /netrid/v1/devices/{id}/interventions` |
| Gói hồ sơ chuyến bay | `b1.flight-record` | `record_id`, mã băm | `GET /v1/records/{id}/verify` |
| Bản trích xuất gói | `b1.flight-record-export` | `export_id`, mã băm | `GET /v1/records/{id}/export` |
| Báo cáo kết quả bay thử | `b1.test-report` | `report_id`, mã băm PDF | `GET /v1/reports/{id}` |
| Báo cáo tháng, đột xuất | `b1.period-report` | `report_id`, mã băm PDF | `GET /v1/period-reports/{id}` |

Lưu ý: tiêu đề JWS của mọi loại trên đều có `typ` = `b1-clearance+jwt` và `kid`; phân biệt loại bằng claim `typ` trong thân.
Bên nhận lệnh (trạm điều khiển, thiết bị) phải từ chối khi chữ ký sai, nội dung không khớp (`id`, `command`, `flight_id`,
`uas_id`), quá hạn, hoặc với I-10 khi `aud` sai hay `seq` không tăng.


# 5. Danh mục endpoint

Phần này sinh tự động từ mã: 163 endpoint trong 25 nhóm. Cột "Quyền / scope" ghi quyền (API lõi, Mục 3.3), scope (API USS, RID) hoặc cách xác thực khác. Người gọi cần một trong các giá trị ghi ở đó.

## 5.1. Bảng tổng hợp

#### Chung

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/v1/disclaimers` | — |
| GET | `/v1/signing-keys` | — |

#### Danh tính

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/v1/me` | đã đăng nhập |
| POST | `/v1/organizations` | user.manage |
| POST | `/v1/users` | user.manage |
| GET | `/v1/users/{user_id}` | user.manage |
| POST | `/v1/users/{user_id}/roles` | user.manage |
| DELETE | `/v1/users/{user_id}/roles/{assignment_id}` | user.manage |
| POST | `/v1/users/{user_id}/disable` | user.manage |

#### Nhật ký truy vết

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/v1/audit` | audit.read |
| GET | `/v1/audit/verify` | audit.read |
| GET | `/v1/audit/anchor` | audit.read |

#### Đăng ký và hồ sơ

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| POST | `/v1/registry/customers` | customer.manage |
| PATCH | `/v1/registry/customers/{customer_id}` | customer.manage |
| GET | `/v1/registry/customers/me` | request.own |
| POST | `/v1/registry/pilots` | request.own |
| GET | `/v1/registry/pilots` | flight.read_all, request.own |
| POST | `/v1/registry/aircraft` | request.own |
| GET | `/v1/registry/aircraft` | flight.read_all, request.own |
| GET | `/v1/registry/aircraft/{aircraft_id}` | flight.read_all, request.own |
| PATCH | `/v1/registry/aircraft/{aircraft_id}` | request.own |
| POST | `/v1/registry/documents` | request.own |
| GET | `/v1/registry/documents` | flight.read_all, request.own |
| POST | `/v1/registry/documents/{document_id}/verify` | registry.verify |
| POST | `/v1/registry/aircraft/{aircraft_id}/verify-device` | registry.verify |
| POST | `/v1/registry/aircraft/{aircraft_id}/verify-registration` | registry.verify, request.own |
| POST | `/v1/registry/aircraft/{aircraft_id}/conformance` | conformance.record |
| GET | `/v1/registry/aircraft/{aircraft_id}/conformance` | flight.read_all, request.own |
| GET | `/v1/registry/eligibility` | flight.read_all, request.own |

#### Xếp lịch

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| POST | `/v1/scheduling/requests` | request.own |
| GET | `/v1/scheduling/requests` | flight.read_all, request.own |
| GET | `/v1/scheduling/requests/{request_id}` | flight.read_all, request.own |
| POST | `/v1/scheduling/requests/{request_id}/recheck` | request.own |
| POST | `/v1/scheduling/requests/{request_id}/cancel` | request.own, schedule.manage |
| GET | `/v1/scheduling/availability` | đã đăng nhập |
| GET | `/v1/scheduling/queue` | đã đăng nhập |
| POST | `/v1/scheduling/runs` | schedule.manage |
| GET | `/v1/scheduling/runs/{run_id}` | flight.read_all, schedule.manage |
| GET | `/v1/scheduling/params` | đã đăng nhập |
| PUT | `/v1/scheduling/params/{key}` | schedule.manage |

#### Thông báo

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/v1/notifications` | request.own |
| POST | `/v1/notifications/{notification_id}/read` | request.own |

#### I-01 Cổng tỉnh

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| POST | `/gateway/v1/applications` | province.submit |
| GET | `/gateway/v1/applications/{application_id}` | province.submit |

#### Chuyến bay

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/v1/flights/{flight_id}` | flight.read_all |
| POST | `/v1/flights/{flight_id}/takeoff-clearance` | flight.clear_takeoff |
| GET | `/v1/flights/{flight_id}/operational-intents` | flight.read_all |
| GET | `/v1/flights/{flight_id}/clearance` | flight.read_all |
| GET | `/v1/flights/{flight_id}/weather` | flight.read_all |

#### Lịch trực

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| POST | `/v1/duty/shifts` | duty.manage |
| GET | `/v1/duty/shifts` | flight.read_all |
| POST | `/v1/duty/shifts/{shift_id}/cancel` | duty.manage |

#### Rủi ro thời tiết

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/v1/weather/assess` | flight.read_all, schedule.manage |

#### Vùng trời

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/v1/airspace/blocks` | airspace.read |
| PATCH | `/v1/airspace/blocks/{block_id}/vertical` | airspace.manage |
| GET | `/v1/airspace/constraints` | airspace.read |
| GET | `/v1/airspace/state` | airspace.read |
| GET | `/v1/airspace/geofence` | airspace.read |
| POST | `/v1/airspace/activations` | airspace.manage |
| GET | `/v1/airspace/activations` | flight.read_all |
| POST | `/v1/airspace/activations/plan` | airspace.manage |
| GET | `/v1/airspace/activations/{activation_id}` | flight.read_all |
| GET | `/v1/airspace/activations/{activation_id}/package` | flight.read_all |
| POST | `/v1/airspace/activations/{activation_id}/coordination` | airspace.manage |
| POST | `/v1/airspace/activations/{activation_id}/activate` | airspace.manage |
| POST | `/v1/airspace/activations/{activation_id}/close` | airspace.manage |
| POST | `/v1/airspace/activations/{activation_id}/cancel` | airspace.manage |
| GET | `/v1/airspace/events` | airspace.read |
| GET | `/v1/airspace/stream` | airspace.read |

#### I-07 Telemetry

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| POST | `/telemetry/v1/flights/{flight_id}/samples` | request.own |
| POST | `/telemetry/v1/flights/{flight_id}/backfill` | request.own |
| GET | `/telemetry/v1/flights/{flight_id}/rejected` | flight.read_all, request.own |
| POST | `/telemetry/v1/flights/{flight_id}/mavlink` | request.own |
| GET | `/telemetry/v1/flights/{flight_id}/commands` | request.own |
| POST | `/telemetry/v1/flights/{flight_id}/commands/{command_id}/ack` | request.own |

#### Telemetry (vận hành)

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/v1/flights/{flight_id}/telemetry` | flight.read_all, request.own |
| GET | `/v1/flights/{flight_id}/timeline` | flight.read_all, request.own |

#### Kiểm tra tuân thủ CT-1…8

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| POST | `/v1/ct-sessions` | conformance.record, request.own |
| GET | `/v1/ct-sessions/{session_id}` | conformance.record, flight.read_all, request.own |
| POST | `/v1/ct-sessions/{session_id}/marks` | conformance.record, request.own |
| POST | `/v1/ct-sessions/{session_id}/evaluate` | conformance.record, request.own |

#### I-06 Trạm RIS

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/ris/v1/stations/{station_id}/policy` | station.submit |
| POST | `/ris/v1/stations/{station_id}/records` | station.submit |

#### Giám sát

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/v1/surveillance/degradation` | airspace.read |
| GET | `/v1/surveillance/tracks` | flight.read_all |
| GET | `/v1/surveillance/stations` | airspace.read |
| GET | `/v1/surveillance/stations/{station_id}/quality` | airspace.read |
| GET | `/v1/surveillance/centerline` | airspace.read |
| GET | `/v1/surveillance/flights/{flight_id}/rid-reconciliation` | flight.read_all |
| GET | `/v1/alerts` | flight.read_all |
| POST | `/v1/alerts/{alert_id}/acknowledge` | alert.ack |
| GET | `/v1/alerts/events` | flight.read_all |
| GET | `/v1/live` | flight.read_all |
| GET | `/v1/live/stream` | flight.read_all |

#### Thang dừng, nhiệm vụ, sự cố

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| POST | `/v1/stops` | stop.issue |
| GET | `/v1/stops` | flight.read_all |
| GET | `/v1/stops/{stop_id}` | flight.read_all |
| POST | `/v1/stops/{stop_id}/lift` | stop.issue |
| POST | `/v1/missions` | mission.manage |
| GET | `/v1/missions` | flight.read_all |
| GET | `/v1/missions/{mission_id}` | flight.read_all |
| POST | `/v1/missions/{mission_id}/end` | mission.manage |
| GET | `/v1/commands` | flight.read_all |
| GET | `/v1/commands/{command_id}` | flight.read_all |
| GET | `/v1/incidents` | flight.read_all |
| POST | `/v1/incidents` | stop.issue |
| GET | `/v1/incidents/{incident_id}` | flight.read_all |
| POST | `/v1/incidents/{incident_id}/sign` | stop.issue |

#### Hồ sơ chuyến bay, bằng chứng

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| POST | `/v1/flights/{flight_id}/records` | record.manage |
| GET | `/v1/flights/{flight_id}/records` | flight.read_all |
| GET | `/v1/records` | flight.read_all |
| GET | `/v1/records/{record_id}` | flight.read_all |
| GET | `/v1/records/{record_id}/download` | data.personal_read |
| GET | `/v1/records/{record_id}/replay` | flight.read_all |
| GET | `/v1/flights/{flight_id}/replay` | flight.read_all |
| GET | `/v1/records/{record_id}/verify` | flight.read_all |
| POST | `/v1/flights/{flight_id}/reports` | report.edit |
| GET | `/v1/reports` | flight.read_all |
| GET | `/v1/reports/{report_id}` | flight.read_all |
| PATCH | `/v1/reports/{report_id}` | report.edit |
| POST | `/v1/reports/{report_id}/sign` | report.sign |
| GET | `/v1/reports/{report_id}/pdf` | flight.read_all |
| POST | `/v1/period-reports` | report.edit |
| GET | `/v1/period-reports` | flight.read_all |
| GET | `/v1/period-reports/{report_id}` | flight.read_all |
| PATCH | `/v1/period-reports/{report_id}` | report.edit |
| POST | `/v1/period-reports/{report_id}/refresh` | report.edit |
| POST | `/v1/period-reports/{report_id}/sign` | report.sign |
| GET | `/v1/period-reports/{report_id}/pdf` | flight.read_all |

#### I-10 Network Remote ID (chờ duyệt)

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| POST | `/v1/netrid/devices` | registry.verify |
| GET | `/v1/netrid/devices` | flight.read_all |
| POST | `/v1/netrid/devices/{device_id}/revoke` | registry.verify |
| POST | `/netrid/v1/devices/{device_id}/heartbeat` | Device JWS |
| GET | `/netrid/v1/devices/{device_id}/interventions` | Device JWS |
| POST | `/netrid/v1/devices/{device_id}/interventions/{command_id}/ack` | Device JWS |

#### Quản lý dữ liệu

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/v1/data/catalog` | audit.read, data.manage, flight.read_all |
| GET | `/v1/data/retention` | audit.read, data.manage |
| GET | `/v1/data/backup` | audit.read, data.manage |
| POST | `/v1/data/retention/run` | data.manage |
| GET | `/v1/records/{record_id}/export` | flight.read_all |

#### I-03 Chỉ đọc cho cơ quan quản lý

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/oversight/v1/snapshot` | oversight.read |
| GET | `/oversight/v1/snapshot.geojson` | oversight.read |
| GET | `/oversight/v1/blocks` | oversight.read |
| GET | `/oversight/v1/flights` | oversight.read |

#### USS (F3548)

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/uss/v1/operational_intents/{entityid}` | utm.strategic_coordination |
| GET | `/uss/v1/operational_intents/{entityid}/telemetry` | utm.conformance_monitoring_sa |
| POST | `/uss/v1/operational_intents` | utm.strategic_coordination |
| POST | `/uss/v1/constraints` | utm.availability_arbitration, utm.conformance_monitoring_sa, utm.constraint_management, utm.constraint_processing, utm.strategic_coordination |
| POST | `/uss/v1/reports` | utm.availability_arbitration, utm.conformance_monitoring_sa, utm.constraint_management, utm.constraint_processing, utm.strategic_coordination |

#### Network Remote ID (F3411)

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/rid/v2/uss/flights` | rid.display_provider |
| GET | `/rid/v2/uss/flights/{flight_id}/details` | rid.display_provider |

#### Kiểm thử InterUSS

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/flight_planning/v1/status` | interuss.flight_planning.direct_automated_test |
| PUT | `/flight_planning/v1/flight_plans/{flight_plan_id}` | interuss.flight_planning.plan |
| DELETE | `/flight_planning/v1/flight_plans/{flight_plan_id}` | interuss.flight_planning.plan |
| POST | `/flight_planning/v1/clear_area_requests` | interuss.flight_planning.direct_automated_test |
| GET | `/flight_planning/v1/user_notifications` | interuss.flight_planning.plan |
| GET | `/versioning/versions/{system_identity}` | interuss.versioning.read_system_versions |
| PUT | `/rid/injection/tests/{test_id}` | rid.inject_test_data |
| DELETE | `/rid/injection/tests/{test_id}/{version}` | rid.inject_test_data |
| GET | `/rid/injection/user_notifications` | rid.inject_test_data |

#### Giám sát vận hành

| Phương thức | Đường dẫn | Quyền / scope |
|-------|----------------------------------------|---------------------------|
| GET | `/healthz` | — |
| GET | `/readyz` | — |
| GET | `/metrics` | — |

## 5.2. Chung

Thông tin chung và khoá công khai của B1.

### GET /v1/disclaimers

Các câu miễn trừ hiển thị trên giao diện (ví dụ: cho phép cất cánh không phải phép bay).

- **Xác thực:** không cần

**Phản hồi:** 200

### GET /v1/signing-keys

Khoá công khai của B1 (JWKS) để kiểm chữ ký bản ghi cho phép cất cánh.

- **Xác thực:** không cần

**Phản hồi:** 200

## 5.3. Danh tính

Tài khoản, tổ chức, vai trò (F-12). Tài khoản phải được cấp ở đây trước khi đăng nhập được.

### GET /v1/me

Thông tin tài khoản đang đăng nhập: vai trò, tổ chức, trạng thái MFA.

- **Xác thực:** OIDC; mọi tài khoản đã cấp

**Phản hồi:** 200

### POST /v1/organizations

Tạo tổ chức.

- **Xác thực:** OIDC; quyền `user.manage` (MFA)

**Thân yêu cầu:** `OrgIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `name` | string | có | dài ≥ 1; dài ≤ 200 |
| `kind` | string | có | mẫu `^(corridor\|customer\|regulator\|auditor)$` |

**Phản hồi:** 201; 422: `HTTPValidationError`

### POST /v1/users

Cấp tài khoản (gắn với `iss`, `sub` của bên cấp danh tính).

- **Xác thực:** OIDC; quyền `user.manage` (MFA)

**Thân yêu cầu:** `UserIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `issuer` | string | có |  |
| `subject` | string | có |  |
| `display_name` | string | có |  |
| `org_id` | string (uuid) \| null |  |  |
| `expires_at` | string (date-time) \| null |  |  |
| `roles` | mảng `Role` |  | mặc định `[]` |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/users/{user_id}

Xem một tài khoản và vai trò của tài khoản.

- **Xác thực:** OIDC; quyền `user.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `user_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/users/{user_id}/roles

Gán vai trò, có thời hạn hiệu lực.

- **Xác thực:** OIDC; quyền `user.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `user_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `RoleIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `role` | `Role` | có |  |
| `valid_to` | string (date-time) \| null |  |  |

**Phản hồi:** 201; 422: `HTTPValidationError`

### DELETE /v1/users/{user_id}/roles/{assignment_id}

Thu hồi một vai trò đã gán.

- **Xác thực:** OIDC; quyền `user.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `user_id` | path | string (uuid) | có |  |
| `assignment_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/users/{user_id}/disable

Khoá tài khoản.

- **Xác thực:** OIDC; quyền `user.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `user_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.4. Nhật ký truy vết

Nhật ký có chuỗi mã băm, giữ ≥5 năm (F-12).

### GET /v1/audit

Tra cứu nhật ký truy vết.

- **Xác thực:** OIDC; quyền `audit.read`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `after_seq` | query | integer |  | mặc định `0` |
| `limit` | query | integer |  | mặc định `100` |
| `action` | query | string \| null |  |  |
| `target_id` | query | string \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/audit/verify

Kiểm chuỗi mã băm; kèm `anchor_seq`, `anchor_hash` đã công bố thì kiểm thêm mốc đó còn nguyên.

- **Xác thực:** OIDC; quyền `audit.read`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `anchor_seq` | query | integer \| null |  |  |
| `anchor_hash` | query | string \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/audit/anchor

Mã băm đầu chuỗi để công bố ra ngoài B1 (báo cáo tháng, gửi cơ quan quản lý).

- **Xác thực:** OIDC; quyền `audit.read`

**Phản hồi:** 200

## 5.5. Đăng ký và hồ sơ

Hồ sơ khách hàng, người điều khiển, phương tiện, giấy tờ, kiểm tra tuân thủ (F-01).

### POST /v1/registry/customers

Lập hồ sơ khách hàng, đặt hạng.

- **Xác thực:** OIDC; quyền `customer.manage` (MFA)

**Thân yêu cầu:** `CustomerIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `org_id` | string (uuid) | có |  |
| `name` | string | có | dài ≥ 1; dài ≤ 200 |
| `unified_id` | string \| null |  | dài ≤ 64 |
| `tier` | một trong `A`, `B`, `C` |  | mặc định `"C"` |
| `kind` | một trong `operator`, `training` |  | mặc định `"operator"` |

**Phản hồi:** 201; 422: `HTTPValidationError`

### PATCH /v1/registry/customers/{customer_id}

Sửa hồ sơ khách hàng.

- **Xác thực:** OIDC; quyền `customer.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `customer_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `CustomerPatch`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `tier` | một trong `A`, `B`, `C` \| null |  |  |
| `status` | một trong `active`, `suspended` \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/registry/customers/me

Hồ sơ khách hàng của tài khoản đang đăng nhập.

- **Xác thực:** OIDC; quyền `request.own`

**Phản hồi:** 200

### POST /v1/registry/pilots

Khách hàng khai báo người điều khiển.

- **Xác thực:** OIDC; quyền `request.own`

**Thân yêu cầu:** `PilotIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `full_name` | string | có | dài ≥ 1; dài ≤ 200 |
| `unified_id` | string \| null |  | dài ≤ 64 |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/registry/pilots

Danh sách người điều khiển (khách hàng chỉ thấy của mình).

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `customer_id` | query | string (uuid) \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/registry/aircraft

Khách hàng khai báo phương tiện bay.

- **Xác thực:** OIDC; quyền `request.own`

**Thân yêu cầu:** `AircraftIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `uas_id` | string | có | Số sê-ri ANSI/CTA-2063-A; dài ≥ 4; dài ≤ 40 |
| `vn_registration_no` | string \| null |  | dài ≤ 40 |
| `model` | string \| null |  |  |
| `mtow_kg` | number | có | > 0 |
| `max_speed_ms` | number | có | > 0 |
| `in_testing` | boolean |  | mặc định `true` |
| `flight_mgmt_device_id` | string \| null |  |  |
| `config_ref` | string |  | Phiên bản phần mềm bay tự động và cấu hình vô tuyến; dài ≤ 100; mặc định `""` |
| `weather_limits` | object \| null |  |  |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/registry/aircraft

Danh sách phương tiện (khách hàng chỉ thấy của mình).

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `customer_id` | query | string (uuid) \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/registry/aircraft/{aircraft_id}

Xem một phương tiện.

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `aircraft_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### PATCH /v1/registry/aircraft/{aircraft_id}

Sửa thông tin phương tiện.

- **Xác thực:** OIDC; quyền `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `aircraft_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `AircraftPatch`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `vn_registration_no` | string \| null |  |  |
| `in_testing` | boolean \| null |  |  |
| `flight_mgmt_device_id` | string \| null |  |  |
| `config_ref` | string \| null |  |  |
| `weather_limits` | object \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/registry/documents

Nộp giấy tờ (vào trạng thái đã nộp, chờ xác nhận).

- **Xác thực:** OIDC; quyền `request.own`

**Thân yêu cầu:** `DocumentIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `owner_type` | một trong `aircraft`, `pilot`, `customer` | có |  |
| `owner_id` | string (uuid) | có |  |
| `kind` | một trong `registration_certificate`, `temporary_registration`, `technical_status_certificate`, `pilot_licence`, `test_permit`, `flight_permit`, `insurance` | có |  |
| `number` | string | có | dài ≥ 1; dài ≤ 80 |
| `valid_from` | string (date-time) \| null |  |  |
| `valid_to` | string (date-time) \| null |  |  |
| `file_ref` | string \| null |  |  |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/registry/documents

Danh sách giấy tờ.

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `customer_id` | query | string (uuid) \| null |  |  |
| `status` | query | string \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/registry/documents/{document_id}/verify

Xác nhận hoặc từ chối giấy tờ.

- **Xác thực:** OIDC; quyền `registry.verify` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `document_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `VerifyIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `decision` | một trong `verified`, `rejected` | có |  |
| `note` | string \| null |  | dài ≤ 500 |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/registry/aircraft/{aircraft_id}/verify-device

Xác nhận thiết bị quản lý hoạt động bay của phương tiện.

- **Xác thực:** OIDC; quyền `registry.verify` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `aircraft_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/registry/aircraft/{aircraft_id}/verify-registration

Tra số đăng ký Việt Nam qua mô-đun I-02. Khớp sê-ri và còn hiệu lực thì tạo giấy chứng nhận đăng ký đã xác nhận.

- **Xác thực:** OIDC; quyền `registry.verify` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `aircraft_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/registry/aircraft/{aircraft_id}/conformance

Biên bản có hiệu lực 12 tháng hoặc đến khi đổi phương tiện, phần mềm bay tự động hay cấu hình vô tuyến.

- **Xác thực:** OIDC; quyền `conformance.record` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `aircraft_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `ConformanceIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `test` | một trong `CT-1`, `CT-2`, `CT-3`, `CT-4`, `CT-5`, `CT-6`, `CT-7`, `CT-8` | có |  |
| `passed` | boolean | có |  |
| `tested_at` | string (date-time) | có |  |
| `measured` | object \| null |  |  |
| `report_ref` | string \| null |  |  |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/registry/aircraft/{aircraft_id}/conformance

Kết quả CT-1…8 đã ghi của phương tiện, mới nhất trước.

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `aircraft_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/registry/eligibility

Xem trước điều kiện hồ sơ cho một khung bay. Việc chặn và ghi lý do do dịch vụ xếp lịch làm.

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `aircraft_id` | query | string (uuid) | có |  |
| `pilot_id` | query | string (uuid) | có |  |
| `start` | query | string (date-time) | có |  |
| `end` | query | string (date-time) | có |  |
| `bvlos` | query | boolean |  | mặc định `true` |
| `stage` | query | một trong `request`, `final` |  | mặc định `"request"` |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.6. Xếp lịch

Yêu cầu bay, hàng chờ, kỳ xếp lịch (F-02).

### POST /v1/scheduling/requests

Gửi yêu cầu bay (khung giờ, khối). Giấy phép phải có trước, nếu không bị chặn khi gửi.

- **Xác thực:** OIDC; quyền `request.own`

**Thân yêu cầu:** `RequestBody`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `aircraft_id` | string (uuid) | có |  |
| `pilot_id` | string (uuid) | có |  |
| `priority_group` | integer |  | Nhóm ưu tiên theo Phụ lục 05 của Đề án Hành lang; ≥ 1; ≤ 4; mặc định `3` |
| `bvlos` | boolean |  | mặc định `true` |
| `block_ids` | mảng string | có | ≥ 1 phần tử |
| `items` | mảng `ItemBody` | có | ≥ 1 phần tử |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/scheduling/requests

Danh sách yêu cầu bay.

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `status` | query | string \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/scheduling/requests/{request_id}

Xem một yêu cầu bay và các mục còn thiếu.

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `request_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/scheduling/requests/{request_id}/recheck

Khách hàng xin kiểm lại hồ sơ của yêu cầu sau khi bổ sung.

- **Xác thực:** OIDC; quyền `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `request_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/scheduling/requests/{request_id}/cancel

Huỷ yêu cầu bay (khách hàng huỷ của mình, Trưởng bộ phận huỷ bất kỳ).

- **Xác thực:** OIDC; quyền `request.own` hoặc `schedule.manage`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `request_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/scheduling/availability

Công khai cho mọi tài khoản: khung còn trống, số khung đang chờ (Mục 4.3).

- **Xác thực:** OIDC; mọi tài khoản đã cấp

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `start` | query | string (date) | có |  |
| `end` | query | string (date) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/scheduling/queue

Công khai số thứ tự và vị trí trong hàng chờ, không lộ tên khách hàng.

- **Xác thực:** OIDC; mọi tài khoản đã cấp

**Phản hồi:** 200

### POST /v1/scheduling/runs

Chạy kỳ xếp lịch ngay (thường chạy tự động 16:00 bằng `python -m b1.scheduling.cron`).

- **Xác thực:** OIDC; quyền `schedule.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `as_of` | query | string (date-time) \| null |  |  |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/scheduling/runs/{run_id}

Kết quả một kỳ xếp lịch.

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `schedule.manage`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `run_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/scheduling/params

Tham số xếp lịch đang dùng.

- **Xác thực:** OIDC; mọi tài khoản đã cấp

**Phản hồi:** 200

### PUT /v1/scheduling/params/{key}

Đổi một tham số xếp lịch.

- **Xác thực:** OIDC; quyền `schedule.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `key` | path | string | có |  |

**Thân yêu cầu:** `ParamBody`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `value` | object | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.7. Thông báo

Thông báo cho khách hàng.

### GET /v1/notifications

Thông báo của khách hàng.

- **Xác thực:** OIDC; quyền `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `unread` | query | boolean |  | mặc định `false` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/notifications/{notification_id}/read

Đánh dấu đã đọc.

- **Xác thực:** OIDC; quyền `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `notification_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.8. I-01 Cổng tỉnh

Cổng đăng ký bay của tỉnh gửi hồ sơ vào B1. Hợp đồng nháp: `api/i01-i09-province-training.openapi.yaml`.

### POST /gateway/v1/applications

Cổng tỉnh gửi một hồ sơ đăng ký chuyến bay. Gửi lại cùng `externalRef` trả kết quả cũ; khách hàng chưa có hồ sơ trong B1 bị từ chối `CUSTOMER_UNKNOWN`.

- **Xác thực:** OIDC; quyền `province.submit`
- **Hợp đồng I-01/I-09:** `i01-i09-province-training.openapi.yaml`, `POST /v1/applications`

**Thân yêu cầu:** `ApplicationIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `externalRef` | string | có | dài ≥ 1; dài ≤ 100 |
| `customer` | `CustomerRef` | có |  |
| `pilot` | `PilotRef` | có |  |
| `aircraft` | `AircraftRef` | có |  |
| `priorityGroup` | integer | có | ≥ 1; ≤ 4 |
| `bvlos` | boolean |  | mặc định `true` |
| `training` | boolean |  | mặc định `false` |
| `requestedSlots` | mảng `SlotRef` | có | ≥ 1 phần tử |
| `documents` | mảng `DocRef` |  | mặc định `[]` |

**Phản hồi (theo hợp đồng):** 201 (Đã nhận; trả số thứ tự (chính thức hoặc tạm).): `ApplicationStatus`; 400 (Sai lược đồ.)

### GET /gateway/v1/applications/{application_id}

Trạng thái hồ sơ, kết quả kiểm tra và lịch đã xếp.

- **Xác thực:** OIDC; quyền `province.submit`
- **Hợp đồng I-01/I-09:** `i01-i09-province-training.openapi.yaml`, `GET /v1/applications/{applicationId}`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `application_id` | path | string (uuid) | có |  |

**Phản hồi (theo hợp đồng):** 200 (OK): `ApplicationStatus`; 404 (Không có.)

## 5.9. Chuyến bay

Chuyến bay, cho phép cất cánh (F-04), ý định bay F3548, thời tiết.

### GET /v1/flights/{flight_id}

Xem một chuyến bay.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/flights/{flight_id}/takeoff-clearance

F-04: chỉ Cán bộ an toàn bay trực ban và Trưởng bộ phận (khi trực), có MFA; danh mục kiểm tra; ký điện tử.

Không phải phép bay (Đặc tả Mục 1). Bản ghi đã ký đọc lại ở GET /v1/flights/{id}/clearance.

- **Xác thực:** OIDC; quyền `flight.clear_takeoff` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `ClearanceIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `weather` | `CheckItem` | có |  |
| `ris_stations` | `CheckItem` | có |  |
| `network` | `CheckItem` | có |  |
| `conformance_monitoring` | `CheckItem` | có |  |
| `emergency_plan` | `CheckItem` | có |  |
| `confirm` | `True` | có | Người cho phép xác nhận đã kiểm tra và ký |
| `statement` | string \| null |  | dài ≤ 1000 |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/flights/{flight_id}/operational-intents

Ý định bay F3548 B1 đã gửi lên DSS cho chuyến (mới nhất ở cuối), kể cả lỗi gửi gần nhất.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Phản hồi:** 200: mảng object; 422: `HTTPValidationError`

### GET /v1/flights/{flight_id}/clearance

Bản ghi cho phép cất cánh đã ký (JWS).

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/flights/{flight_id}/weather

Rủi ro thời tiết của chuyến (Mục 4.5): được bay, thận trọng, không bay, theo khối, kèm tham số quyết định. Trong khung
giờ bay xét số đo mới nhất; trước đó xét dự báo cho khung giờ.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.10. Lịch trực

Ca trực của Trưởng bộ phận và Cán bộ an toàn bay trực ban.

### POST /v1/duty/shifts

Tạo ca trực.

- **Xác thực:** OIDC; quyền `duty.manage` (MFA)

**Thân yêu cầu:** `ShiftIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `user_id` | string (uuid) | có |  |
| `role` | một trong `corridor_head`, `duty_safety_officer` | có |  |
| `starts_at` | string (date-time) | có |  |
| `ends_at` | string (date-time) | có |  |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/duty/shifts

Danh sách ca trực.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `at` | query | string (date-time) \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/duty/shifts/{shift_id}/cancel

Huỷ ca trực.

- **Xác thực:** OIDC; quyền `duty.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `shift_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.11. Rủi ro thời tiết

Đánh giá thời tiết được bay / thận trọng / không bay.

### GET /v1/weather/assess

Xét rủi ro thời tiết cho khung giờ và khối bất kỳ (xếp lịch F-02: dùng dự báo; trước khi cho phép cất cánh: số đo).

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `schedule.manage`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `block` | query | mảng string | có | Khối, lặp lại cho nhiều khối |
| `start` | query | string (date-time) | có |  |
| `end` | query | string (date-time) | có |  |
| `uas_id` | query | string \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.12. Vùng trời

Khối vùng trời, ràng buộc, rào địa lý, kích hoạt khối và gói dữ liệu kích hoạt (F-03, I-05).

### GET /v1/airspace/blocks

Danh sách khối vùng trời của hành lang.

- **Xác thực:** OIDC; quyền `airspace.read`

**Phản hồi:** 200

### PATCH /v1/airspace/blocks/{block_id}/vertical

Tầng độ cao khai thác của khối (D3 chưa chốt; mặc định 20–150 m so với mặt đất). Áp cho kế hoạch lập sau đó.

- **Xác thực:** OIDC; quyền `airspace.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `block_id` | path | string | có |  |

**Thân yêu cầu:** `VerticalIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `floor_m` | number | có | ≥ 0 |
| `floor_ref` | một trong `AGL`, `AMSL`, `WGS84` |  | mặc định `"AGL"` |
| `ceiling_m` | number | có | > 0 |
| `ceiling_ref` | một trong `AGL`, `AMSL`, `WGS84` |  | mặc định `"AGL"` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/airspace/constraints

Ràng buộc vùng trời (vùng cấm, hạn chế).

- **Xác thực:** OIDC; quyền `airspace.read`

**Phản hồi:** 200

### GET /v1/airspace/state

Trạng thái hiện tại của mọi khối, kèm số thứ tự sự kiện cuối.

- **Xác thực:** OIDC; quyền `airspace.read`

**Phản hồi:** 200

### GET /v1/airspace/geofence

Rào địa lý đang áp dụng.

- **Xác thực:** OIDC; quyền `airspace.read`

**Phản hồi:** 200

### POST /v1/airspace/activations

Lập một đợt kích hoạt khối.

- **Xác thực:** OIDC; quyền `airspace.manage` (MFA)

**Thân yêu cầu:** `ActivationIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `block_id` | string | có |  |
| `starts_at` | string (date-time) | có |  |
| `ends_at` | string (date-time) | có |  |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/airspace/activations

Danh sách đợt kích hoạt.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `start` | query | string (date-time) \| null |  |  |
| `end` | query | string (date-time) \| null |  |  |
| `block_id` | query | string \| null |  |  |
| `state` | query | string \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/airspace/activations/plan

Lập kế hoạch kích hoạt cho mọi chuyến đã xếp lịch trong ngày (giờ Việt Nam), mỗi khối mỗi khung giờ một kế hoạch.

- **Xác thực:** OIDC; quyền `airspace.manage` (MFA)

**Thân yêu cầu:** `PlanIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `day` | string (date) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/airspace/activations/{activation_id}

Xem một đợt kích hoạt.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `activation_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/airspace/activations/{activation_id}/package

Gói dữ liệu kích hoạt: văn bản cho công văn, GeoJSON, ED-269, hoặc nội dung chuẩn (json). Mã băm ở X-Package-SHA256.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `activation_id` | path | string (uuid) | có |  |
| `format` | query | một trong `text`, `geojson`, `ed269`, `json` |  | mặc định `"text"` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/airspace/activations/{activation_id}/coordination

Ghi kết quả hiệp đồng với cơ quan điều hành bay.

- **Xác thực:** OIDC; quyền `airspace.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `activation_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `CoordinationIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `result` | một trong `approved`, `rejected` | có |  |
| `package_sha256` | string | có | Mã băm của gói đã gửi đi hiệp đồng; dài ≥ 64; dài ≤ 64 |
| `reference` | string | có | Số công văn hoặc số điện hiệp đồng; dài ≥ 1; dài ≤ 200 |
| `counterpart` | string | có | Cơ quan, người hiệp đồng; dài ≥ 1; dài ≤ 200 |
| `note` | string \| null |  | dài ≤ 2000 |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/airspace/activations/{activation_id}/activate

Kích hoạt khối sau hiệp đồng.

- **Xác thực:** OIDC; quyền `airspace.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `activation_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/airspace/activations/{activation_id}/close

Đóng khối.

- **Xác thực:** OIDC; quyền `airspace.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `activation_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/airspace/activations/{activation_id}/cancel

Huỷ đợt kích hoạt.

- **Xác thực:** OIDC; quyền `airspace.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `activation_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/airspace/events

Sự kiện vùng trời sau một số thứ tự (đọc bù khi mất luồng SSE).

- **Xác thực:** OIDC; quyền `airspace.read`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `after` | query | integer |  | mặc định `0` |
| `limit` | query | integer |  | ≤ 1000; mặc định `200` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/airspace/stream

Luồng Server-Sent Events của trạng thái vùng trời. Trình duyệt đọc bằng fetch (gửi được tiêu đề Authorization).

- **Xác thực:** OIDC; quyền `airspace.read`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `after` | query | integer \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.13. I-07 Telemetry

Bộ chuyển đổi telemetry, trạm điều khiển của khách. Hợp đồng: `api/i07-telemetry.openapi.yaml`.

### POST /telemetry/v1/flights/{flight_id}/samples

Một lô mẫu (≤1 giây dữ liệu). Mẫu sai lược đồ bị loại và liệt kê trong `rejected`, mẫu đúng vẫn được nhận.

- **Xác thực:** OIDC; quyền `request.own`
- **Hợp đồng I-07:** `i07-telemetry.openapi.yaml`, `POST /v1/flights/{flightId}/samples`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `TelemetryBatch` theo hợp đồng I-07 (Phụ lục B). B1 kiểm lược đồ này trong mã.

**Phản hồi (theo hợp đồng):** 202 (Đã nhận. Mẫu sai lược đồ bị loại và liệt kê trong `rejected`.): `BatchAck`; 400; 401; 403 (Chuyến bay không thuộc khách hàng này, hoặc chưa được cho phép cất cánh.): `Problem`; 409 (Chuyến bay đã đóng; không nhận thêm mẫu thời gian thực (gửi bù dùng `/backfill`).): `Problem`; 429

### POST /telemetry/v1/flights/{flight_id}/backfill

Gửi bù sau mất kết nối, giữ nhãn thời gian gốc (CT-8). Mẫu đã có (cùng chuyến, UAS ID, timeSource) bị bỏ qua.

- **Xác thực:** OIDC; quyền `request.own`
- **Hợp đồng I-07:** `i07-telemetry.openapi.yaml`, `POST /v1/flights/{flightId}/backfill`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `TelemetryBatch` theo hợp đồng I-07 (Phụ lục B). B1 kiểm lược đồ này trong mã.

**Phản hồi (theo hợp đồng):** 202 (Đã nhận.): `BatchAck`; 400; 429 (Vượt hạn mức gửi bù của chuyến (mặc định 200 mẫu/giây, xô 600 mẫu: một phút mất kết nối ở 10 Hz gửi bù được ngay). Chờ theo Retry-After rồi gửi lại lô đó. Mẫu thời gian thực (/samples) không chịu hạn mức này.)

### GET /telemetry/v1/flights/{flight_id}/rejected

Mẫu bị loại và lý do, để khách sửa bộ phát.

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `request.own`
- **Hợp đồng I-07:** `i07-telemetry.openapi.yaml`, `GET /v1/flights/{flightId}/rejected`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Phản hồi (theo hợp đồng):** 200 (Danh sách.)

### POST /telemetry/v1/flights/{flight_id}/mavlink

Gán sysid MAVLink vào chuyến để cổng UDP biết bản tin thuộc chuyến nào.

- **Xác thực:** OIDC; quyền `request.own`
- **Hợp đồng I-07:** `i07-telemetry.openapi.yaml`, `POST /v1/flights/{flightId}/mavlink`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `BindingIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `sysid` | integer | có | MAVLink system id của phương tiện; ≥ 1; ≤ 255 |
| `signing_key_hex` | string \| null |  | Khoá ký MAVLink v2 (32 byte). Có khoá thì B1 bỏ bản tin không ký hoặc sai chữ ký; mẫu `^[0-9a-fA-F]{64}$` |

**Phản hồi (theo hợp đồng):** 201 (Đã gán.); 403

### GET /telemetry/v1/flights/{flight_id}/commands

Lệnh đang mở cho chuyến (seq > after). `wait` > 0: chờ tới khi có lệnh hoặc hết giờ (hỏi vòng dài).

Mỗi lệnh có chữ ký JWS ES256 của B1 (`signature`), kiểm bằng khoá ở /v1/signing-keys. Trạm điều khiển phải xác nhận
trong 5 giây và cho phương tiện thi hành; B1 kiểm thi hành qua telemetry.

- **Xác thực:** OIDC; quyền `request.own`
- **Hợp đồng I-07:** `i07-telemetry.openapi.yaml`, `GET /v1/flights/{flightId}/commands`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |
| `after` | query | integer |  | mặc định `0` |
| `wait` | query | number |  | ≥ 0; ≤ 25; mặc định `0` |

**Phản hồi (theo hợp đồng):** 200 (Lệnh đang mở.); 404

### POST /telemetry/v1/flights/{flight_id}/commands/{command_id}/ack

Trạm điều khiển xác nhận đã nhận lệnh (chấp nhận hoặc từ chối, nêu lý do).

- **Xác thực:** OIDC; quyền `request.own`
- **Hợp đồng I-07:** `i07-telemetry.openapi.yaml`, `POST /v1/flights/{flightId}/commands/{commandId}/ack`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |
| `command_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `b1__control__api__AckIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `result` | một trong `accepted`, `rejected` | có |  |
| `detail` | string \| null |  | dài ≤ 300 |

**Phản hồi (theo hợp đồng):** 200 (Đã ghi xác nhận; trả trạng thái lệnh.); 404

## 5.14. Telemetry (vận hành)

Đọc telemetry đã lưu cho vận hành và khách hàng.

### GET /v1/flights/{flight_id}/telemetry

Mẫu đã lưu, kèm ba nhãn thời gian: tại nguồn, B1 nhận, ghi vào CSDL.

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |
| `start` | query | string (date-time) \| null |  |  |
| `end` | query | string (date-time) \| null |  |  |
| `limit` | query | integer |  | ≤ 200000; mặc định `20000` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/flights/{flight_id}/timeline

Trục thời gian chung (mặc định 10 Hz) với nhãn `measured` / `interpolated` / `gap` cho từng mốc.

- **Xác thực:** OIDC; quyền `flight.read_all` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |
| `start` | query | string (date-time) \| null |  |  |
| `end` | query | string (date-time) \| null |  |  |
| `hz` | query | number |  | ≥ 1; ≤ 20; mặc định `10.0` |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.15. Kiểm tra tuân thủ CT-1…8

Phiên kiểm tra tuân thủ bộ phát telemetry.

### POST /v1/ct-sessions

Mở phiên kiểm tra tuân thủ CT-1…8 cho một phương tiện.

- **Xác thực:** OIDC; quyền `conformance.record` hoặc `request.own`

**Thân yêu cầu:** `SessionIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `aircraft_id` | string (uuid) | có |  |
| `tests` | mảng một trong `CT-1`, `CT-2`, `CT-3`, `CT-4`, `CT-5`, `CT-6`, `CT-7`, `CT-8` |  | mặc định `["CT-1", "CT-2", "CT-3", "CT-4", "CT-5", "CT-6", "CT-7", "CT-8"]` |
| `official` | boolean |  | Chỉ Kỹ thuật viên bay thử: kết quả ghi vào hồ sơ phương tiện; mặc định `false` |
| `rtk_ref` | `RtkRef` \| null |  | Điểm chuẩn RTK cho CT-4 |
| `min_duration_s` | integer |  | CT-1, CT-2 cần 30 phút; phiên tự kiểm có thể ngắn hơn; ≥ 60; ≤ 7200; mặc định `1800` |
| `disconnect_s` | integer |  | ≥ 10; ≤ 600; mặc định `60` |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/ct-sessions/{session_id}

Xem phiên kiểm tra.

- **Xác thực:** OIDC; quyền `conformance.record` hoặc `flight.read_all` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `session_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/ct-sessions/{session_id}/marks

Đánh dấu đoạn thử: đứng yên tại điểm RTK (CT-4), chạy tải (CT-7), ngắt kết nối (CT-8).

- **Xác thực:** OIDC; quyền `conformance.record` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `session_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `MarkIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `kind` | một trong `static_start`, `static_end`, `load_start`, `load_end`, `disconnect_start`, `disconnect_end` | có |  |
| `at` | string (date-time) \| null |  | Mặc định là giờ B1 nhận yêu cầu |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/ct-sessions/{session_id}/evaluate

Chấm kết quả CT-1…8 của phiên.

- **Xác thực:** OIDC; quyền `conformance.record` hoặc `request.own`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `session_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.16. I-06 Trạm RIS

Máy tính tại 5 trạm RIS. Hợp đồng: `api/i06-ris-station.openapi.yaml`.

### GET /ris/v1/stations/{station_id}/policy

Chính sách cắt giảm hiện hành của trạm (Mục 8.4). Trạm đọc định kỳ, áp, báo lại `policyVersion` trong bản ghi trạng thái.

- **Xác thực:** OIDC; quyền `station.submit`
- **Hợp đồng I-06:** `i06-ris-station.openapi.yaml`, `GET /v1/stations/{stationId}/policy`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `station_id` | path | một trong `RIS-1`, `RIS-2`, `RIS-3`, `RIS-4`, `RIS-5` | có |  |

**Phản hồi (theo hợp đồng):** 200 (Chính sách; trạm áp và báo lại `policyVersion` trong bản ghi trạng thái): `StationPolicy`

### POST /ris/v1/stations/{station_id}/records

Trạm gửi một lô bản ghi đã chuẩn hoá (gửi bù hoặc thử nghiệm).

- **Xác thực:** OIDC; quyền `station.submit`
- **Hợp đồng I-06:** `i06-ris-station.openapi.yaml`, `POST /v1/stations/{stationId}/records`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `station_id` | path | một trong `RIS-1`, `RIS-2`, `RIS-3`, `RIS-4`, `RIS-5` | có |  |

**Thân yêu cầu:** đối tượng JSON; lược đồ theo chuẩn hoặc kiểm trong mã.

**Phản hồi (theo hợp đồng):** 202 (Đã nhận.); 400 (Sai lược đồ.)

## 5.17. Giám sát

Vết giám sát, trạm, suy giảm, cảnh báo, bản đồ trực tiếp (F-05, F-06).

### GET /v1/surveillance/degradation

Mức suy giảm từng trạm và cả hành lang, chính sách cắt giảm và trạm đã áp chưa, khối đang khoá xếp lịch do mất trạm.

- **Xác thực:** OIDC; quyền `airspace.read`

**Phản hồi:** 200

### GET /v1/surveillance/tracks

Vết ADS-B đã gộp và vết Broadcast Remote ID. `status: degraded` khi quá 15 giây, kèm vòng bất định.

- **Xác thực:** OIDC; quyền `flight.read_all`

**Phản hồi:** 200

### GET /v1/surveillance/stations

Trạng thái 5 trạm và mức suy giảm (L0, L1 4G/5G, L2 mất trạm, L4 bộ lưu điện), thời tiết đo gần nhất.

- **Xác thực:** OIDC; quyền `airspace.read`

**Phản hồi:** 200

### GET /v1/surveillance/stations/{station_id}/quality

Chất lượng dữ liệu một trạm: độ trễ trạm → B1 và nguồn → trạm theo luồng (p50, p95, p99, lớn nhất), khoảng trống lớn
nhất, tần suất Remote ID từng UAS ID, trạng thái đồng hồ PTP. Dùng khi thử thực địa và chẩn đoán trạm. Tối đa 24 giờ.

- **Xác thực:** OIDC; quyền `airspace.read`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `station_id` | path | một trong `RIS-1`, `RIS-2`, `RIS-3`, `RIS-4`, `RIS-5` | có |  |
| `since` | query | string (date-time) \| null |  | Mặc định 10 phút trước |
| `until` | query | string (date-time) \| null |  | Mặc định bây giờ |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/surveillance/centerline

Tim tuyến dùng cho giám sát lệch tuyến, kèm ngưỡng vùng bình thường và vùng dự phòng (D6).

- **Xác thực:** OIDC; quyền `airspace.read`

**Phản hồi:** 200

### GET /v1/surveillance/flights/{flight_id}/rid-reconciliation

Tỷ lệ đối chiếu Broadcast Remote ID với telemetry của chuyến (AT-05).

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/alerts

Danh sách cảnh báo.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `open` | query | boolean |  | mặc định `false` |
| `flight_id` | query | string (uuid) \| null |  |  |
| `kind` | query | string \| null |  |  |
| `limit` | query | integer |  | ≤ 2000; mặc định `200` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/alerts/{alert_id}/acknowledge

Người vận hành xác nhận đã thấy (và có thể đóng) cảnh báo; ghi nhật ký.

- **Xác thực:** OIDC; quyền `alert.ack` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `alert_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `b1__monitoring__api__AckIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `resolve` | boolean |  | mặc định `false` |
| `note` | string \| null |  | dài ≤ 1000 |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/alerts/events

Sự kiện cảnh báo (đọc bù).

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `after` | query | integer |  | mặc định `0` |
| `limit` | query | integer |  | ≤ 2000; mặc định `500` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/live

Ảnh chụp bản đồ trực tiếp: chuyến, vết, cảnh báo đang mở.

- **Xác thực:** OIDC; quyền `flight.read_all`

**Phản hồi:** 200

### GET /v1/live/stream

Luồng SSE cho bản đồ trực tiếp: sự kiện cảnh báo ngay khi có (`alert`), ảnh chụp vị trí `hz` lần mỗi giây (`live`).

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `after` | query | integer \| null |  |  |
| `hz` | query | number |  | ≥ 0.5; ≤ 10; mặc định `5.0` |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.18. Thang dừng, nhiệm vụ, sự cố

Lệnh dừng 3 cấp (F-07), nhiệm vụ an ninh – quốc phòng (F-08), lệnh xuống, báo cáo sự cố (F-09).

### POST /v1/stops

Ra lệnh dừng. Chỉ Cán bộ an toàn bay trực ban và Trưởng bộ phận (khi trực), có xác thực đa yếu tố, ghi nhật ký.

- **Xác thực:** OIDC; quyền `stop.issue` (MFA)

**Thân yêu cầu:** `StopIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `level` | một trong `1`, `2`, `3` | có | 1 dừng thiết bị, 2 dừng khối, 3 dừng toàn hành lang |
| `action` | một trong `HOLD`, `RTL`, `LAND` |  | Phương tiện đang bay phải: HOLD dừng tại chỗ, RTL quay về, LAND hạ cánh; mặc định `"LAND"` |
| `reason` | string | có | dài ≥ 3; dài ≤ 500 |
| `flight_id` | string (uuid) \| null |  |  |
| `block_id` | string \| null |  |  |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/stops

Danh sách lệnh dừng.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `active` | query | boolean |  | mặc định `false` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/stops/{stop_id}

Xem một lệnh dừng.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `stop_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/stops/{stop_id}/lift

Mở lại khối, hành lang khi Ban công tác liên ngành đã xác nhận (ghi số văn bản). Chuyến bị rút cho phép phải cho phép lại.

- **Xác thực:** OIDC; quyền `stop.issue` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `stop_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `Confirmation`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `reference` | string | có | Số văn bản xác nhận của Ban công tác liên ngành; dài ≥ 2; dài ≤ 200 |
| `confirmed_by` | string | có | Người, đơn vị xác nhận; dài ≥ 2; dài ≤ 200 |
| `confirmed_at` | string (date-time) \| null |  |  |
| `note` | string \| null |  | dài ≤ 1000 |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/missions

Kích hoạt chế độ phục vụ nhiệm vụ: huỷ lịch trong vùng và khung giờ, lệnh hạ cánh cho mọi chuyến đang bay trong vùng,
chặn xếp lịch mới. Bộ Quốc phòng, Bộ Công an chỉ đọc trên B1: Trưởng bộ phận kích hoạt theo văn bản yêu cầu.

- **Xác thực:** OIDC; quyền `mission.manage` (MFA)

**Thân yêu cầu:** `MissionIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `request_reference` | string | có | Số văn bản yêu cầu của cơ quan có thẩm quyền; dài ≥ 2; dài ≤ 200 |
| `requesting_agency` | string | có | dài ≥ 2; dài ≤ 200 |
| `block_ids` | mảng string \| null |  | Để trống: toàn hành lang |
| `starts_at` | string (date-time) \| null |  | Để trống: ngay bây giờ |
| `ends_at` | string (date-time) | có |  |
| `note` | string \| null |  | dài ≤ 1000 |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/missions

Danh sách nhiệm vụ.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `active` | query | boolean |  | mặc định `false` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/missions/{mission_id}

Xem một nhiệm vụ.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `mission_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/missions/{mission_id}/end

Kết thúc chế độ phục vụ nhiệm vụ.

- **Xác thực:** OIDC; quyền `mission.manage` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `mission_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `Confirmation`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `reference` | string | có | Số văn bản xác nhận của Ban công tác liên ngành; dài ≥ 2; dài ≤ 200 |
| `confirmed_by` | string | có | Người, đơn vị xác nhận; dài ≥ 2; dài ≤ 200 |
| `confirmed_at` | string (date-time) \| null |  |  |
| `note` | string \| null |  | dài ≤ 1000 |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/commands

Danh sách lệnh đã gửi tới phương tiện và trạng thái xác nhận, thi hành.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | query | string (uuid) \| null |  |  |
| `open` | query | boolean |  | mặc định `false` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/commands/{command_id}

Xem một lệnh.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `command_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/incidents

Danh sách báo cáo sự cố.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `state` | query | một trong `draft`, `submitted` \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/incidents

Người trực ghi một sự cố B1 chưa tự phát hiện. B1 lập bản nháp ngay.

- **Xác thực:** OIDC; quyền `stop.issue` (MFA)

**Thân yêu cầu:** `IncidentIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `title` | string | có | dài ≥ 3; dài ≤ 300 |
| `severity` | một trong `warning`, `critical` |  | mặc định `"critical"` |
| `flight_ids` | mảng string (uuid) |  |  |
| `started_at` | string (date-time) \| null |  |  |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/incidents/{incident_id}

Xem một báo cáo sự cố.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `incident_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/incidents/{incident_id}/sign

Ký báo cáo sự cố: phải đăng nhập lại trong 10 phút (như ký cho phép cất cánh). Hạn ký: 10 phút từ khi xảy ra.

- **Xác thực:** OIDC; quyền `stop.issue` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `incident_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `SignIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `narrative` | string | có | Diễn biến, nguyên nhân sơ bộ, biện pháp đã làm; dài ≥ 10; dài ≤ 10000 |
| `confirm` | `True` | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.19. Hồ sơ chuyến bay, bằng chứng

Gói hồ sơ niêm phong, phát lại, báo cáo kết quả bay thử, báo cáo tháng (F-09, F-10).

### POST /v1/flights/{flight_id}/records

Lập một phiên bản gói hồ sơ mới cho chuyến. B1 tự lập phiên bản 1 sau hạ cánh; phiên bản cũ giữ nguyên.

- **Xác thực:** OIDC; quyền `record.manage`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `RecordIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `reason` | string | có | Lý do lập phiên bản mới, ví dụ có mẫu gửi bù muộn; dài ≥ 3; dài ≤ 300 |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/flights/{flight_id}/records

Các phiên bản gói hồ sơ của chuyến.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/records

Gói mới nhất của mỗi chuyến, mới trước (chọn chuyến để phát lại).

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `limit` | query | integer |  | ≥ 1; ≤ 500; mặc định `50` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/records/{record_id}

Xem một gói hồ sơ (siêu dữ liệu, mã băm).

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `record_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/records/{record_id}/download

Tệp ZIP gốc niêm phong (có dữ liệu cá nhân, cần quyền đọc dữ liệu cá nhân; người khác dùng /export). B1 băm lại trước khi
trả; mã băm ở header X-Record-SHA256. Mỗi lần tải được ghi nhật ký kèm mục đích.

- **Xác thực:** OIDC; quyền `data.personal_read`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `record_id` | path | string (uuid) | có |  |
| `purpose` | query | string | có | Mục đích, xem GET /v1/data/catalog |

**Phản hồi:** 200 (Tệp ZIP, có manifest.json): `application/zip`; 422: `HTTPValidationError`

### GET /v1/records/{record_id}/replay

Phát lại từ đúng gói này: telemetry lấy mẫu lại 10 Hz (cột `series`, khung thứ i ở t0 + i/10 giây), sự kiện, thời tiết,
Remote ID trên cùng trục thời gian (`t_ms` tính từ t0). `open_ms`: thời gian B1 mở gói và dựng dữ liệu.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `record_id` | path | string (uuid) | có |  |

**Phản hồi:** 200 (Dữ liệu phát lại dạng cột, 10 Hz); 422: `HTTPValidationError`

### GET /v1/flights/{flight_id}/replay

Phát lại từ phiên bản gói mới nhất của chuyến.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/records/{record_id}/verify

Kiểm niêm phong: mã băm của tệp trong kho, chữ ký của B1, mã băm từng tệp theo manifest.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `record_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/flights/{flight_id}/reports

Lập phiên bản nháp mới (ví dụ dùng gói lập lại sau khi có mẫu gửi bù muộn). B1 tự lập nháp đầu tiên khi có gói.

- **Xác thực:** OIDC; quyền `report.edit`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `ReportDraftIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `record_id` | string (uuid) \| null |  | Gói dùng cho báo cáo; bỏ trống là phiên bản mới nhất |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/reports

Danh sách báo cáo kết quả bay thử.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `state` | query | một trong `draft`, `signed` \| null |  |  |
| `flight_id` | query | string (uuid) \| null |  |  |
| `limit` | query | integer |  | ≥ 1; ≤ 500; mặc định `100` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/reports/{report_id}

Xem một báo cáo kết quả bay thử.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `report_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### PATCH /v1/reports/{report_id}

Sửa phần văn bản của bản nháp. Số liệu do B1 tính từ gói, không sửa được.

- **Xác thực:** OIDC; quyền `report.edit`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `report_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `ReportEditIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `objectives` | string \| null |  | Mục tiêu và phạm vi bay thử; dài ≤ 5000 |
| `conclusion` | string \| null |  | Kết luận; dài ≤ 5000 |
| `notes` | object \| null |  | Ghi chú theo nhóm (khoá nhóm → văn bản; rỗng để xoá) |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/reports/{report_id}/sign

Trưởng bộ phận ký (xác thực đa yếu tố). B1 dựng PDF, lưu kho ghi một lần, ký JWS; báo cáo đã ký không sửa được.

- **Xác thực:** OIDC; quyền `report.sign` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `report_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `ReportSignIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `confirm` | boolean | có | Xác nhận đã đọc toàn bộ báo cáo và giới hạn phép đo |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/reports/{report_id}/pdf

Tải PDF báo cáo kết quả bay thử.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `report_id` | path | string (uuid) | có |  |

**Phản hồi:** 200 (PDF báo cáo đã ký): `application/pdf`; 422: `HTTPValidationError`

### POST /v1/period-reports

Lập báo cáo tháng hoặc đột xuất. Báo cáo tháng đã có bản nháp thì tính lại số liệu; đã ký thì 409.

- **Xác thực:** OIDC; quyền `report.edit`

**Thân yêu cầu:** `PeriodReportIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `kind` | một trong `monthly`, `ad_hoc` | có |  |
| `month` | string \| null |  | Báo cáo tháng: YYYY-MM (giờ Việt Nam); mẫu `^\d{4}-(0[1-9]\|1[0-2])$` |
| `start` | string (date-time) \| null |  | Báo cáo đột xuất: đầu kỳ (có múi giờ) |
| `end` | string (date-time) \| null |  | Báo cáo đột xuất: cuối kỳ (không gồm) |
| `reason` | string \| null |  | Báo cáo đột xuất: ai yêu cầu, vì sao (bắt buộc); dài ≤ 500 |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/period-reports

Danh sách báo cáo tháng, đột xuất.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `kind` | query | một trong `monthly`, `ad_hoc` \| null |  |  |
| `state` | query | một trong `draft`, `signed` \| null |  |  |
| `limit` | query | integer |  | ≥ 1; ≤ 500; mặc định `100` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/period-reports/{report_id}

Xem một báo cáo tháng, đột xuất.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `report_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### PATCH /v1/period-reports/{report_id}

Sửa tóm tắt, ghi chú của bản nháp. Số liệu do B1 tính, không sửa được.

- **Xác thực:** OIDC; quyền `report.edit`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `report_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `PeriodReportEditIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `summary` | string \| null |  | Tóm tắt, đánh giá chung của kỳ; dài ≤ 10000 |
| `notes` | object \| null |  | Ghi chú theo nhóm (khoá nhóm → văn bản; rỗng để xoá) |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/period-reports/{report_id}/refresh

Tính lại số liệu của bản nháp (ví dụ sau khi có báo cáo sự cố gửi muộn).

- **Xác thực:** OIDC; quyền `report.edit`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `report_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/period-reports/{report_id}/sign

Trưởng bộ phận ký (xác thực đa yếu tố). B1 tính lại số liệu, dựng PDF, lưu kho ghi một lần, ký JWS.

- **Xác thực:** OIDC; quyền `report.sign` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `report_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** `ReportSignIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `confirm` | boolean | có | Xác nhận đã đọc toàn bộ báo cáo và giới hạn phép đo |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/period-reports/{report_id}/pdf

Tải PDF báo cáo tháng, đột xuất.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `report_id` | path | string (uuid) | có |  |

**Phản hồi:** 200 (PDF báo cáo đã ký): `application/pdf`; 422: `HTTPValidationError`

## 5.20. I-10 Network Remote ID (chờ duyệt)

Duyệt thiết bị và kênh lệnh qua thiết bị Network Remote ID. **[tạm]** chờ Phụ lục 07. Hợp đồng: `api/i10-netrid-device.openapi.yaml`.

### POST /v1/netrid/devices

Duyệt một thiết bị Network Remote ID cho UAS ID. Chỉ Trưởng bộ phận (xác thực đa yếu tố), ghi nhật ký.

- **Xác thực:** OIDC; quyền `registry.verify` (MFA)

**Thân yêu cầu:** `DeviceIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `device_id` | string | có | Số sê-ri thiết bị; dài ≥ 3; dài ≤ 64; mẫu `^[A-Za-z0-9._:-]+$` |
| `uas_id` | string | có | UAS ID của phương tiện gắn thiết bị; dài ≥ 3; dài ≤ 64 |
| `profile` | một trong `identification`, `guardian` | có | identification: chỉ nhận dạng; guardian: giám hộ, can thiệp được bộ điều khiển bay |
| `public_jwk` | object | có | Khoá công khai EC P-256 (JWK) của thiết bị, dùng kiểm chữ ký yêu cầu |
| `note` | string \| null |  | dài ≤ 500 |

**Phản hồi:** 201; 422: `HTTPValidationError`

### GET /v1/netrid/devices

Danh sách thiết bị Network Remote ID đã duyệt.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `uas_id` | query | string \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /v1/netrid/devices/{device_id}/revoke

Thu hồi thiết bị. Muốn đổi khoá thì thu hồi rồi đăng ký lại.

- **Xác thực:** OIDC; quyền `registry.verify` (MFA)

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `device_id` | path | string | có |  |

**Thân yêu cầu:** `RevokeIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `reason` | string | có | dài ≥ 3; dài ≤ 500 |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /netrid/v1/devices/{device_id}/heartbeat

Nhịp tim, mỗi 1–5 giây. Thiết bị được coi là trực tuyến nếu có nhịp tim hoặc hỏi vòng trong 5 giây gần nhất.

- **Xác thực:** `Authorization: Device <JWS>` (Mục 3.5)
- **Hợp đồng I-10:** `i10-netrid-device.openapi.yaml`, `POST /netrid/v1/devices/{deviceId}/heartbeat`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `device_id` | path | string | có |  |

**Thân yêu cầu:** `HeartbeatIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `ready` | boolean | có | Thiết bị sẵn sàng thi hành lệnh |
| `fc_link` | boolean \| null |  | Liên kết với bộ điều khiển bay (cấu hình giám hộ) |
| `lat` | number \| null |  | ≥ -90; ≤ 90 |
| `lon` | number \| null |  | ≥ -180; ≤ 180 |
| `alt_m` | number \| null |  |  |
| `firmware` | string \| null |  | dài ≤ 64 |

**Phản hồi (theo hợp đồng):** 200 (Đã nhận); 401

### GET /netrid/v1/devices/{device_id}/interventions

Bản tin can thiệp cho các lệnh đang mở của UAS ID gắn thiết bị, có commandSeq > `after`. `wait` > 0: hỏi vòng dài.

Mỗi bản tin là JWS ES256 của B1 (khoá ở /v1/signing-keys), typ b1.i10.intervention, aud = mã thiết bị, seq tăng dần,
exp 30 giây. Thiết bị kiểm chữ ký, aud, exp, seq, UAS ID rồi mới thi hành; khử trùng theo commandId.

- **Xác thực:** `Authorization: Device <JWS>` (Mục 3.5)
- **Hợp đồng I-10:** `i10-netrid-device.openapi.yaml`, `GET /netrid/v1/devices/{deviceId}/interventions`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `device_id` | path | string | có |  |
| `after` | query | integer |  | ≥ 0; mặc định `0` |
| `wait` | query | number |  | ≥ 0; ≤ 25; mặc định `0` |

**Phản hồi (theo hợp đồng):** 200 (Danh sách bản tin, có thể rỗng); 401

### POST /netrid/v1/devices/{device_id}/interventions/{command_id}/ack

Thiết bị xác nhận (chấp nhận hoặc từ chối) một lệnh.

- **Xác thực:** `Authorization: Device <JWS>` (Mục 3.5)
- **Hợp đồng I-10:** `i10-netrid-device.openapi.yaml`, `POST /netrid/v1/devices/{deviceId}/interventions/{commandId}/ack`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `command_id` | path | string (uuid) | có |  |
| `device_id` | path | string | có |  |

**Thân yêu cầu:** `DeviceAckIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `result` | một trong `accepted`, `rejected` | có |  |
| `detail` | string \| null |  | dài ≤ 300 |

**Phản hồi (theo hợp đồng):** 200 (Trạng thái lệnh sau xác nhận. ackChannel là kênh xác nhận trước (https, mqtt, mavlink hoặc netrid).); 401; 404 (Không có lệnh này cho phương tiện gắn thiết bị)

## 5.21. Quản lý dữ liệu

Danh mục, thời hạn lưu, sao lưu, trích xuất (F-11).

### GET /v1/data/catalog

Ba nhóm dữ liệu, kho thuộc nhóm nào, thời hạn lưu đang cấu hình, cách xử lý khi hết hạn, mục đích trích xuất.

- **Xác thực:** OIDC; quyền `audit.read` hoặc `data.manage` hoặc `flight.read_all`

**Phản hồi:** 200

### GET /v1/data/retention

Số bản ghi, bản ghi cũ nhất, số đến hạn của từng kho.

- **Xác thực:** OIDC; quyền `audit.read` hoặc `data.manage`

**Phản hồi:** 200

### GET /v1/data/backup

Tình trạng sao lưu (Mục 8.2): lưu trữ WAL liên tục, bản sao CSDL và kho gói hồ sơ ở kho cục bộ và kho ngoài nơi đặt hệ
thống, lần diễn tập khôi phục gần nhất; các vấn đề đang có (cũng phát cảnh báo BACKUP).

- **Xác thực:** OIDC; quyền `audit.read` hoặc `data.manage`

**Phản hồi:** 200

### POST /v1/data/retention/run

Áp thời hạn lưu. Nhóm chưa chốt hạn bỏ qua; gói hồ sơ, báo cáo, nhật ký kiểm toán không bị xoá.

- **Xác thực:** OIDC; quyền `data.manage` (MFA)

**Thân yêu cầu:** `RetentionRunIn`

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `dry_run` | boolean |  | true: chỉ đếm; false: xoá dữ liệu quá hạn (không hoàn tác); mặc định `true` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /v1/records/{record_id}/export

Trích xuất gói cho một mục đích. `auto`: bản đầy đủ nếu có quyền đọc dữ liệu cá nhân, không thì bản làm mờ.
Header X-Export-SHA256 và X-Export-Signature (JWS của B1). Mỗi lần trích xuất, kể cả bị từ chối, được ghi nhật ký.

- **Xác thực:** OIDC; quyền `flight.read_all`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `record_id` | path | string (uuid) | có |  |
| `purpose` | query | một trong `incident_investigation`, `test_report`, `province_handover`, `audit`, `authority_request`, `customer_copy` | có | Mục đích trích xuất |
| `profile` | query | một trong `auto`, `full`, `redacted` |  | mặc định `"auto"` |
| `note` | query | string \| null |  | dài ≤ 300 |

**Phản hồi:** 200 (ZIP trích xuất, manifest ghi gói gốc và cách làm mờ): `application/zip`; 422: `HTTPValidationError`

## 5.22. I-03 Chỉ đọc cho cơ quan quản lý

API chỉ đọc cho tỉnh và cơ quan quản lý.

### GET /oversight/v1/snapshot

Chuyến đã cho phép cất cánh hoặc đang bay: vị trí, vận tốc, quỹ đạo dự kiến; trạng thái từng khối.

- **Xác thực:** OIDC; quyền `oversight.read`

**Phản hồi:** 200

### GET /oversight/v1/snapshot.geojson

Như /snapshot, dạng GeoJSON: khối (Polygon), chuyến (Point có độ cao), quỹ đạo dự đoán 60 giây (LineString).

- **Xác thực:** OIDC; quyền `oversight.read`

**Phản hồi:** 200: `application/geo+json`

### GET /oversight/v1/blocks

Trạng thái khối: đang kích hoạt hay không, đợt kích hoạt hiện tại và sắp tới, tầng độ cao kèm hệ quy chiếu.

- **Xác thực:** OIDC; quyền `oversight.read`

**Phản hồi:** 200

### GET /oversight/v1/flights

Danh sách chuyến đã xếp lịch (và đã cho phép, đang bay, đã hạ cánh) có khung giờ giao khoảng [from, to), tối đa 31 ngày.

- **Xác thực:** OIDC; quyền `oversight.read`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `from` | query | string (date-time) \| null |  | RFC 3339; mặc định bây giờ |
| `to` | query | string (date-time) \| null |  | RFC 3339; mặc định +7 ngày |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.23. USS (F3548)

API USS của B1 theo ASTM F3548-21 cho USS khác. Lược đồ thân và phản hồi theo chuẩn.

### GET /uss/v1/operational_intents/{entityid}

Chi tiết ý định bay của B1 (GetOperationalIntentDetailsResponse).

- **Xác thực:** token hệ sinh thái UTM, scope: `utm.strategic_coordination`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `entityid` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /uss/v1/operational_intents/{entityid}/telemetry

Vị trí tàu bay khi ý định đang Nonconforming hoặc Contingent (GetOperationalIntentTelemetryResponse).

- **Xác thực:** token hệ sinh thái UTM, scope: `utm.conformance_monitoring_sa`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `entityid` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /uss/v1/operational_intents

USS khác báo ý định của họ đổi hoặc bị xoá (PutOperationalIntentDetailsParameters).

- **Xác thực:** token hệ sinh thái UTM, scope: `utm.strategic_coordination`

**Thân yêu cầu:** `PutOperationalIntentDetailsParameters` theo chuẩn ASTM.

**Phản hồi:** 204; 422: `HTTPValidationError`

### POST /uss/v1/constraints

B1 không đăng ký nhận ràng buộc (notify_for_constraints=false); nhận cho đúng giao diện rồi bỏ qua.

- **Xác thực:** token hệ sinh thái UTM, scope: `utm.availability_arbitration` hoặc `utm.conformance_monitoring_sa` hoặc `utm.constraint_management` hoặc `utm.constraint_processing` hoặc `utm.strategic_coordination`

**Thân yêu cầu:** đối tượng JSON; lược đồ theo chuẩn hoặc kiểm trong mã.

**Phản hồi:** 204; 422: `HTTPValidationError`

### POST /uss/v1/reports

USS khác báo lỗi trao đổi với B1 (ErrorReport). Ghi nhật ký truy vết để đội vận hành xem.

- **Xác thực:** token hệ sinh thái UTM, scope: `utm.availability_arbitration` hoặc `utm.conformance_monitoring_sa` hoặc `utm.constraint_management` hoặc `utm.constraint_processing` hoặc `utm.strategic_coordination`

**Thân yêu cầu:** `ErrorReport` theo chuẩn ASTM.

**Phản hồi:** 201; 422: `HTTPValidationError`

## 5.24. Network Remote ID (F3411)

B1 là Remote ID Service Provider theo ASTM F3411-22a.

### GET /rid/v2/uss/flights

Chuyến B1 trong khung nhìn (GetFlightsResponse). Đường chéo khung nhìn tối đa 7 km.

- **Xác thực:** token hệ sinh thái UTM, scope: `rid.display_provider`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `view` | query | string | có | lat1,lng1,lat2,lng2 |
| `recent_positions_duration` | query | number |  | mặc định `0.0` |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /rid/v2/uss/flights/{flight_id}/details

Định danh của một chuyến (GetFlightDetailsResponse).

- **Xác thực:** token hệ sinh thái UTM, scope: `rid.display_provider`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_id` | path | string | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.25. Kiểm thử InterUSS

API cho bộ kiểm thử tuân thủ `uss_qualifier` (flight_planning, RID injection, versioning). Chỉ bật trong môi trường thử.

### GET /flight_planning/v1/status

Trạng thái giao diện flight_planning của B1.

- **Xác thực:** token hệ sinh thái UTM, scope: `interuss.flight_planning.direct_automated_test`

**Phản hồi:** 200

### PUT /flight_planning/v1/flight_plans/{flight_plan_id}

Bộ kiểm thử tạo hoặc sửa kế hoạch bay.

- **Xác thực:** token hệ sinh thái UTM, scope: `interuss.flight_planning.plan`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_plan_id` | path | string (uuid) | có |  |

**Thân yêu cầu:** đối tượng JSON; lược đồ theo chuẩn hoặc kiểm trong mã.

**Phản hồi:** 200; 422: `HTTPValidationError`

### DELETE /flight_planning/v1/flight_plans/{flight_plan_id}

Bộ kiểm thử xoá kế hoạch bay.

- **Xác thực:** token hệ sinh thái UTM, scope: `interuss.flight_planning.plan`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `flight_plan_id` | path | string (uuid) | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### POST /flight_planning/v1/clear_area_requests

Bộ kiểm thử xoá mọi kế hoạch trong một vùng.

- **Xác thực:** token hệ sinh thái UTM, scope: `interuss.flight_planning.direct_automated_test`

**Thân yêu cầu:** đối tượng JSON; lược đồ theo chuẩn hoặc kiểm trong mã.

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /flight_planning/v1/user_notifications

Thông báo xung đột người dùng thấy trong khoảng [after, before] (SCD0090, SCD0095); thiếu `before` là tới hiện tại.

- **Xác thực:** token hệ sinh thái UTM, scope: `interuss.flight_planning.plan`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `after` | query | string | có |  |
| `before` | query | string \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /versioning/versions/{system_identity}

Phiên bản B1 đang chạy (GEN0305: USS báo được phiên bản hệ thống trong môi trường thử).

- **Xác thực:** token hệ sinh thái UTM, scope: `interuss.versioning.read_system_versions`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `system_identity` | path | string | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### PUT /rid/injection/tests/{test_id}

Bộ kiểm thử nạp chuyến bay giả lập cho Network Remote ID.

- **Xác thực:** token hệ sinh thái UTM, scope: `rid.inject_test_data`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `test_id` | path | string | có |  |

**Thân yêu cầu:** đối tượng JSON; lược đồ theo chuẩn hoặc kiểm trong mã.

**Phản hồi:** 200; 422: `HTTPValidationError`

### DELETE /rid/injection/tests/{test_id}/{version}

Bộ kiểm thử xoá chuyến giả lập.

- **Xác thực:** token hệ sinh thái UTM, scope: `rid.inject_test_data`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `test_id` | path | string | có |  |
| `version` | path | string | có |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

### GET /rid/injection/user_notifications

Thông báo B1 đã gửi người điều khiển (NET0030, NET0040) trong khoảng [after, before]; thiếu `before` là tới hiện tại.

- **Xác thực:** token hệ sinh thái UTM, scope: `rid.inject_test_data`

| Tham số | Vị trí | Kiểu | Bắt buộc | Mô tả |
|--------------|------|-------------|----|------------------------------|
| `after` | query | string | có |  |
| `before` | query | string \| null |  |  |

**Phản hồi:** 200; 422: `HTTPValidationError`

## 5.26. Giám sát vận hành

Kiểm tra sống, sẵn sàng, chỉ số Prometheus.

### GET /healthz

Tiến trình còn chạy. Không đọc CSDL.

- **Xác thực:** không cần

**Phản hồi:** 200

### GET /readyz

Sẵn sàng phục vụ: CSDL, vòng kiểm giám sát, kênh MQTT, MAVLink, khoá ký. 503 khi chưa.

- **Xác thực:** không cần

**Phản hồi:** 200; 503 (Chưa sẵn sàng)

### GET /metrics

Chỉ số Prometheus. Không chứa dữ liệu cá nhân hay mã chuyến.

- **Xác thực:** token Prometheus hoặc máy cục bộ

**Phản hồi:** 200: `text/plain`

## 5.27. Có trong hợp đồng, chưa triển khai

Các thao tác dưới đây có trong hợp đồng YAML nhưng chưa có trong mã của B1.

| Giao diện | Thao tác | Nội dung | Tệp |
|---|---|---|---|
| I-01/I-09 | `GET /v1/training/flights` | Lịch đã xếp và giờ bay thực tế của chuyến đào tạo | `i01-i09-province-training.openapi.yaml` |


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


# Phụ lục A. Lược đồ dữ liệu của API lõi

Lược đồ lồng trong thân yêu cầu ở Phần 5 (các lược đồ thân yêu cầu cấp ngoài cùng đã trình bày tại endpoint).

### AircraftRef

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `uasId` | string | có | dài ≥ 4; dài ≤ 40 |
| `vnRegistrationNo` | string | có |  |
| `mtowKg` | number | có | > 0 |
| `maxSpeedMs` | number \| null |  | > 0 |

### CheckItem

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `ok` | boolean | có |  |
| `note` | string \| null |  | dài ≤ 1000 |

### CustomerRef

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `unifiedId` | string | có |  |
| `name` | string | có |  |

### DocRef

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `kind` | một trong `registration`, `temporary_registration`, `technical_status`, `pilot_licence`, `test_permit`, `flight_permit`, `insurance` | có |  |
| `number` | string | có |  |
| `validTo` | string (date) | có |  |
| `fileUrl` | string \| null |  |  |

### HTTPValidationError

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `detail` | mảng `ValidationError` |  |  |

### ItemBody

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `day` | string (date) | có |  |
| `slot` | integer | có | ≥ 0 |

### PilotRef

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `unifiedId` | string | có |  |
| `licenceNo` | string \| null |  |  |

### Role

Giá trị: `corridor_head`, `duty_safety_officer`, `radio_network_engineer`, `it_engineer`, `flight_test_technician`, `customer_operator`, `customer_training`, `regulator`, `low_altitude_coordination`, `auditor`, `province_portal`, `ris_station`

### RtkRef

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `lat` | number | có | ≥ -90; ≤ 90 |
| `lon` | number | có | ≥ -180; ≤ 180 |

### SlotRef

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `date` | string (date) | có |  |
| `slotIndex` | integer | có | ≥ 1; ≤ 4 |
| `blockIds` | mảng một trong `block-1`, `block-2`, `block-3`, `block-4` | có | ≥ 1 phần tử |

### ValidationError

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `loc` | mảng string \| integer | có |  |
| `msg` | string | có |  |
| `type` | string | có |  |
| `input` | object |  |  |
| `ctx` | object |  |  |


# Phụ lục B. Lược đồ trong các hợp đồng giao diện

Sinh từ các tệp YAML trong `api/`. Các hợp đồng này là bản nháp, xem Phần 7.

## B.1. I-07: B1 – I-07 Cổng telemetry của khách hàng (phiên bản 0.1.0-draft)

Tệp `api/i07-telemetry.openapi.yaml`.

Xác thực trong hợp đồng: OAuth 2.0 client credentials, scope `telemetry:write` (Gửi telemetry cho chuyến bay của chính khách hàng).

### Command

Lệnh B1 gửi xuống. Cùng dạng trên HTTPS và MQTT.

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `commandId` | string (uuid) | có |  |
| `seq` | integer | có | Tăng dần trên toàn B1 |
| `flightId` | string (uuid) | có |  |
| `uasId` | string | có |  |
| `command` | một trong `HOLD`, `RTL`, `LAND` | có | HOLD dừng tại chỗ, RTL quay về điểm cất cánh, LAND hạ cánh tại chỗ |
| `reason` | string | có | Mã lệnh dừng hoặc nhiệm vụ và lý do |
| `issuedAt` | string (date-time) | có |  |
| `expiresAt` | string (date-time) | có |  |
| `signature` | string | có | JWS ES256 của B1 (khoá công khai ở /v1/signing-keys). Claims: typ = b1.command, id, flight_id, uas_id, command, reason, issued_at, expires_at, issuer. Trạm điều khiển từ chối lệnh khi chữ ký sai, id, command, flight_id khác nội dung, hoặc đã hết hạn. |

### CommandAck

Xác nhận trên MQTT (`b1/v1/commands/{flightId}/ack`).

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `commandId` | string (uuid) | có |  |
| `result` | một trong `accepted`, `rejected` | có |  |
| `detail` | string |  | dài ≤ 300 |

### TelemetryBatch

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `samples` | mảng `TelemetrySample` | có | ≥ 1 phần tử; ≤ 200 phần tử |

### TelemetrySample

11 trường bắt buộc theo Đặc tả B1 Mục 5.2. Đơn vị SI.

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `flightId` | string (uuid) | có |  |
| `uasId` | string | có | UAS ID theo ASTM F3411 (số sê-ri ANSI/CTA-2063-A, số đăng ký hoặc UUID).; dài ≤ 64 |
| `timeSource` | string (date-time) | có | Thời điểm tại nguồn, RFC 3339 UTC có mili giây, ví dụ 2026-11-25T07:20:01.123Z.; mẫu `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$` |
| `position` | object | có |  |
| `position.lat` | number | có | Độ, ≥7 chữ số thập phân; ≥ -90; ≤ 90 |
| `position.lon` | number | có | Độ, ≥7 chữ số thập phân; ≥ -180; ≤ 180 |
| `altitude` | object | có |  |
| `altitude.value` | number | có | Mét |
| `altitude.reference` | `AltitudeReference` | có |  |
| `altitude.agl` | number |  | Độ cao so với mặt đất |
| `velocity` | object | có |  |
| `velocity.groundSpeed` | number | có | m/s; ≥ 0 |
| `velocity.verticalSpeed` | number | có | m/s, dương là lên |
| `velocity.track` | number | có | Độ so với bắc thật; ≥ 0; < 360 |
| `gnss` | object | có |  |
| `gnss.fixType` | một trong `none`, `2d`, `3d`, `dgps`, `rtk_float`, `rtk_fixed` | có |  |
| `gnss.satellites` | integer | có | ≥ 0 |
| `gnss.hdop` | number | có | ≥ 0 |
| `energy` | object \| object | có |  |
| `energy.batteryPercent` | number |  | ≥ 0; ≤ 100 |
| `energy.voltage` | number |  | Vôn; ≥ 0 |
| `energy.fuelPercent` | number |  | ≥ 0; ≤ 100 |
| `flightMode` | object | có |  |
| `flightMode.mode` | string | có | Chế độ bay theo hãng |
| `flightMode.autonomy` | một trong `manual`, `assisted`, `automatic`, `autonomous` | có |  |
| `armed` | boolean | có |  |
| `safetyFlags` | mảng một trong `c2_lost`, `geofence_breach`, `low_battery`, `gnss_degraded`, `failsafe_rtl`, `failsafe_land`, `emergency` | có | Cờ đang bật tại thời điểm mẫu. CT-5 yêu cầu cờ hiện trên B1 ≤2 giây. |
| `c2Link` | object | có |  |
| `c2Link.state` | một trong `ok`, `degraded`, `lost` | có |  |
| `c2Link.rssiDbm` | number |  |  |
| `c2Link.linkQualityPercent` | number |  | ≥ 0; ≤ 100 |

### AltitudeReference

Luôn ghi rõ hệ quy chiếu, không ngầm định.

Giá trị: `WGS84_ELLIPSOID`, `AMSL`, `AGL`

### BatchAck

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `accepted` | integer | có | ≥ 0 |
| `duplicates` | integer |  | Mẫu đã có (cùng flightId, uasId, timeSource), bỏ qua không lỗi; ≥ 0 |
| `rejected` | mảng object | có |  |
| `rejected[].index` | integer | có | ≥ 0 |
| `rejected[].reason` | string | có |  |
| `serverReceivedAt` | string (date-time) | có | Nhãn thời gian thứ ba (thời điểm ghi vào hệ thống), xem D6. |

### Problem

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `type` | string (uri-reference) |  |  |
| `title` | string |  |  |
| `status` | integer |  |  |
| `detail` | string |  |  |
| `instance` | string |  |  |

## B.2. I-06: B1 – I-06 Dữ liệu từ 5 trạm RIS (phiên bản 0.1.0-draft)

Tệp `api/i06-ris-station.openapi.yaml`.

Xác thực trong hợp đồng: mutualTLS Chứng chỉ thiết bị do hành lang cấp cho từng trạm.

### StationId

Giá trị: `RIS-1`, `RIS-2`, `RIS-3`, `RIS-4`, `RIS-5`

### Timestamps

Hai nhãn đầu do trạm gắn; nhãn thứ ba (ghi vào hệ thống) do trung tâm gắn. Xem D6.

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `tSource` | string (date-time) |  | Thời điểm tại nguồn |
| `tStation` | string (date-time) | có | Thời điểm nhận tại trạm theo PTP |

### Altitude

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `value` | number | có |  |
| `reference` | một trong `WGS84_ELLIPSOID`, `AMSL`, `AGL` | có |  |

### Position

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `lat` | number | có | ≥ -90; ≤ 90 |
| `lon` | number | có | ≥ -180; ≤ 180 |

### StationRecord

Một trong: `AdsbRecord` \| `BroadcastRidRecord` \| `WeatherRecord` \| `SpectrumRecord` \| `StationStatusRecord`

### AdsbRecord

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `stream` | `adsb` | có |  |
| `time` | `Timestamps` | có |  |
| `icao24` | string | có | Địa chỉ ICAO 24 bit; mẫu `^[0-9A-F]{6}$` |
| `callsign` | string |  |  |
| `position` | `Position` | có |  |
| `altitude` | `Altitude` | có |  |
| `groundSpeed` | number |  |  |
| `track` | number |  |  |
| `signalDbm` | number | có | Dùng để giữ bản tin tín hiệu tốt nhất khi gộp vết |

### BroadcastRidRecord

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `stream` | `rid` | có |  |
| `time` | `Timestamps` | có |  |
| `transport` | một trong `bt4_legacy`, `bt5_long_range`, `wifi_nan`, `wifi_beacon_2g4`, `wifi_beacon_5g` | có |  |
| `uasId` | string | có |  |
| `uasIdType` | một trong `serial`, `registration`, `uuid`, `specific_session` |  |  |
| `operatorId` | string |  |  |
| `selfId` | string |  |  |
| `position` | `Position` |  |  |
| `altitude` | `Altitude` |  |  |
| `operatorPosition` | `Position` |  |  |
| `signalDbm` | number | có |  |
| `rawMessage` | string |  | Bản tin ASTM F3411 gốc để đối chiếu |

### WeatherRecord

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `stream` | `weather` | có |  |
| `time` | `Timestamps` | có |  |
| `kind` | một trong `measured`, `interpolated`, `extrapolated`, `forecast` | có |  |
| `heightAglM` | number |  | Lớp độ cao của phép đo |
| `windSpeedMs` | number |  |  |
| `windGustMs` | number |  |  |
| `windDirDeg` | number |  |  |
| `rainMmH` | number |  |  |
| `temperatureC` | number |  |  |
| `visibilityM` | number |  |  |
| `cloudBaseM` | number |  |  |
| `lightningKm` | number |  | Khoảng cách sét gần nhất |

### SpectrumRecord

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `stream` | `spectrum` | có |  |
| `time` | `Timestamps` | có |  |
| `bandMhz` | mảng number | có | ≥ 2 phần tử; ≤ 2 phần tử |
| `peakDbm` | number |  |  |
| `noiseFloorDbm` | number |  |  |
| `occupancyPercent` | number |  |  |

### StationStatusRecord

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `stream` | `status` | có |  |
| `time` | `Timestamps` | có |  |
| `backhaul` | một trong `fiber`, `cellular`, `down` | có | Dùng để xác định mức suy giảm L1–L2 |
| `power` | một trong `grid`, `ups`, `down` | có | L4 khi chạy UPS |
| `upsMinutesLeft` | number |  |  |
| `ptpLocked` | boolean | có |  |
| `ptpOffsetNs` | number |  |  |
| `storageFreeGb` | number |  |  |
| `sensors` | object |  |  |
| `policyVersion` | string |  | Phiên bản chính sách cắt giảm trạm đang áp |
| `videoMode` | một trong `4k`, `1080p`, `off` |  |  |
| `videoKbps` | number |  | Tốc độ video đang gửi |
| `cameraOn` | boolean |  |  |
| `spectrumOn` | boolean |  |  |
| `safetyKbps` | number |  | Tốc độ đo được của dữ liệu an toàn (ADS-B |
| `bufferedRecords` | integer |  | Số bản ghi đang chờ gửi bù trong bộ nhớ tại trạm |
| `centralReachable` | boolean |  | Trạm gửi được lên trung tâm ở lần gần nhất |

### StationPolicy

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `stationId` | `StationId` | có |  |
| `level` | một trong `L0`, `L1`, `L2`, `L4`, `unknown` | có | Mức suy giảm B1 tính cho trạm |
| `version` | string | có | Đổi khi chính sách đổi |
| `video` | object | có |  |
| `video.mode` | một trong `4k`, `1080p`, `off` | có |  |
| `video.maxKbps` | number | có |  |
| `camera` | boolean | có | false là tắt camera |
| `spectrum` | boolean | có | false là tắt giám sát phổ |
| `safety` | object | có |  |
| `safety.minKbps` | number | có | Băng thông giữ cho dữ liệu an toàn (0 |
| `safety.cut` | `False` | có | Không bao giờ cắt dữ liệu an toàn |
| `order` | mảng string | có | Thứ tự cắt giảm cố định |
| `reason` | string |  |  |

## B.3. I-10: B1 – I-10 Kênh lệnh qua thiết bị Network Remote ID (giao thức tạm) (phiên bản 0.1.0-draft)

Tệp `api/i10-netrid-device.openapi.yaml`.

Xác thực trong hợp đồng: apiKey `Device <JWS>` ký ES256 bằng khoá riêng của thiết bị; claims sub, iat, jti, htm, htu, bsha.

### Heartbeat

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `ready` | boolean | có | Sẵn sàng thi hành lệnh |
| `fc_link` | boolean \| null |  | Liên kết với bộ điều khiển bay (cấu hình giám hộ) |
| `lat` | number \| null |  | ≥ -90; ≤ 90 |
| `lon` | number \| null |  | ≥ -180; ≤ 180 |
| `alt_m` | number \| null |  |  |
| `firmware` | string \| null |  | dài ≤ 64 |

### Intervention

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `seq` | integer | có | Số thứ tự bản tin theo thiết bị |
| `commandSeq` | integer | có | Số thứ tự lệnh của B1 |
| `commandId` | string (uuid) | có |  |
| `command` | một trong `HOLD`, `RTL`, `LAND` | có |  |
| `envelope` | string | có | JWS ES256 của B1 |

## B.4. I-01/I-09: B1 – I-01 Cổng đăng ký bay của tỉnh và I-09 Bộ phận đào tạo (phiên bản 0.2.0-draft)

Tệp `api/i01-i09-province-training.openapi.yaml`.

Xác thực trong hợp đồng: OAuth 2.0 client credentials, scope `province:applications.write` (Gửi hồ sơ), `province:applications.read` (Đọc trạng thái hồ sơ, kết quả, báo cáo), `training:read` (Đọc lịch và giờ bay đào tạo).

### Application

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `externalRef` | string | có | Mã hồ sơ trên cổng tỉnh |
| `customer` | object | có |  |
| `customer.unifiedId` | string | có | Mã định danh thống nhất (I-08) |
| `customer.name` | string | có |  |
| `pilot` | object | có |  |
| `pilot.unifiedId` | string | có |  |
| `pilot.licenceNo` | string |  |  |
| `aircraft` | object | có |  |
| `aircraft.uasId` | string | có |  |
| `aircraft.vnRegistrationNo` | string | có | Theo Thông tư 78/2026/TT-BCA |
| `aircraft.mtowKg` | number | có |  |
| `aircraft.maxSpeedMs` | number |  |  |
| `priorityGroup` | integer | có | Theo Phụ lục 05 Đề án Hành lang; ≥ 1; ≤ 4 |
| `bvlos` | boolean |  |  |
| `training` | boolean |  | Chuyến của bộ phận đào tạo |
| `requestedSlots` | mảng object | có | ≥ 1 phần tử |
| `requestedSlots[].date` | string (date) | có |  |
| `requestedSlots[].slotIndex` | integer | có | ≥ 1; ≤ 4 |
| `requestedSlots[].blockIds` | mảng một trong `block-1`, `block-2`, `block-3`, `block-4` | có |  |
| `documents` | mảng object | có |  |
| `documents[].kind` | một trong `registration`, `temporary_registration`, `technical_status`, `pilot_licence`, `test_permit`, `flight_permit`, `insurance` | có |  |
| `documents[].number` | string | có |  |
| `documents[].validTo` | string (date) | có |  |
| `documents[].fileUrl` | string (uri) |  |  |

### ApplicationStatus

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `applicationId` | string (uuid) | có |  |
| `externalRef` | string | có |  |
| `queueNo` | string |  | Số thứ tự chính thức đầu tiên (khi đã có); mẫu `^HL-\d{8}-\d{4}$` |
| `queueNos` | mảng string |  | Mọi số của hồ sơ; mỗi bộ khối khác nhau là một yêu cầu bay. Số tạm có dạng TAM-YYYYMMDD-NNNN. |
| `provisional` | boolean |  |  |
| `state` | một trong `received`, `incomplete`, `blocked`, `queued`, `scheduled`, `rejected`, `flown`, `closed` | có |  |
| `blockReasons` | mảng object |  | Khi `incomplete`: mã điều kiện hồ sơ còn thiếu (REGISTRATION, TECHNICAL_STATUS, PILOT_LICENCE, FLIGHT_MGMT_DEVICE, PERMIT, CONFORMANCE, INSURANCE). Khi `rejected`: CUSTOMER_UNKNOWN, CUSTOMER_SUSPENDED, AIRCRAFT_OTHER_CUSTOMER, AIRCRAFT_INCOMPLETE, INVALID_REQUEST. |
| `blockReasons[].rule` | string |  |  |
| `blockReasons[].detail` | string |  |  |
| `scheduledSlots` | mảng object |  |  |
| `scheduledSlots[].startsAt` | string (date-time) |  |  |
| `scheduledSlots[].endsAt` | string (date-time) |  |  |
| `scheduledSlots[].blockIds` | mảng string |  |  |
| `reports` | mảng object |  |  |
| `reports[].kind` | string |  |  |
| `reports[].url` | string (uri) |  |  |
| `reports[].sha256` | string |  |  |

### TrainingFlight

| Trường | Kiểu | Bắt buộc | Mô tả |
|--------------|---------------|----|------------------------------|
| `flightId` | string (uuid) | có |  |
| `pilotUnifiedId` | string |  |  |
| `scheduledStart` | string (date-time) | có |  |
| `scheduledEnd` | string (date-time) | có |  |
| `actualTakeoff` | string (date-time) |  |  |
| `actualLanding` | string (date-time) |  |  |
| `flightTimeSeconds` | integer |  |  |

