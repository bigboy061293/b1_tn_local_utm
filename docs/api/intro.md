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

<!-- GEN:PERMS -->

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
