# Bước 7, chuẩn bị đánh giá an ninh thông tin: kiểm trên bản sao số

Chạy 2026-12-03 (UTC). Danh mục kiểm đầy đủ ở `docs/security-assessment.md`. Số liệu TLS ở `step7-security.json`.

## Cổng TLS (`tools/tls_check.py`)

Cổng vào dựng từ `deploy/ingress/` (nginx 1.25) trước B1. MQTT dựng từ `deploy/mqtt/` (Mosquitto 2.0.20). Chứng chỉ do CA
phát triển cấp: CA khách và CA trạm là hai CA riêng.

| Cổng | TLS 1.2 | TLS 1.3 | Không chứng chỉ khách | Chứng chỉ CA khác | HSTS |
|---|---|---|---|---|---|
| 443 cán bộ, cổng khách hàng | từ chối | nhận (TLS_AES_256_GCM_SHA384) | | | 1 năm |
| 8443 telemetry khách | từ chối | nhận | từ chối | từ chối (chứng chỉ trạm) | |
| 9443 trạm RIS | từ chối | nhận | từ chối | từ chối (chứng chỉ khách) | |
| 8883 MQTT | từ chối | nhận | từ chối | từ chối | |
| Đối chứng: `openssl s_server` mặc định | **nhận** | nhận | | | không có |

Dòng đối chứng cho thấy công cụ thực sự bắt được máy chủ còn nhận TLS 1.2.

Cổng 443 trả 404 cho `/metrics`, `/telemetry/v1/…`, `/ris/v1/…`: kênh khách và trạm chỉ đi qua cổng có chứng chỉ.

## MQTT: ACL theo chuyến

Khách `kh-demo` có chứng chỉ, ACL cho phép đăng telemetry của chuyến mình:

- Đăng vào chuyến của mình: máy chủ trả `Success`, cầu nối B1 nhận được.
- Đăng vào chuyến khác: máy chủ trả `Not authorized`, cầu nối B1 không nhận.

Cầu nối của B1 nối bằng TLS 1.3 với chứng chỉ riêng. `/readyz` báo `mqtt: ok`.

## Lỗi tìm được và đã sửa

**Khách tự khai kết quả TLS (CT-6).** B1 đọc tiêu đề `X-B1-TLS-Version`, `X-B1-Client-Verify` do cổng vào gắn để chấm CT-6,
nhưng nhận các tiêu đề này từ bất kỳ ai. Khách gọi thẳng cổng 8000 của B1 có thể tự khai "TLS 1.3, chứng chỉ đã kiểm" mà không
dùng TLS. Đã sửa: B1 chỉ tin các tiêu đề này từ địa chỉ trong `B1_TRUSTED_PROXIES` (mặc định máy cục bộ). Kiểm thử
`test_tls_headers_only_trusted_from_ingress`.

**MQTT nhận TLS 1.2.** Cầu nối MQTT dùng `PROTOCOL_TLS_CLIENT`, chấp nhận cả TLS 1.2. Đã ép tối thiểu TLS 1.3, kiểm chứng chỉ và
tên máy chủ.

**B1 tự tạo khoá ký khi thiếu.** Tiện khi phát triển, nhưng khi vận hành sẽ lặng lẽ tạo khoá mới, làm chữ ký cũ không kiểm
được bằng khoá đang công bố. Với `B1_DEPLOYMENT=production`, B1 không tự tạo khoá mà dừng khởi động.

## Kiểm cấu hình (`python -m b1.admin security-check`)

Trên cấu hình phát triển, B1 báo 4 mục nghiêm trọng và 4 cảnh báo, đúng như mong đợi:

- Mục nghiêm trọng: chưa bật MFA cho mọi truy cập, JWKS đọc từ tệp, mật khẩu CSDL mặc định, I-02 giả lập.
- Cảnh báo: khoá ký và kho hồ sơ nằm ở `.dev`, chưa có token Prometheus, chưa theo dõi sao lưu.

Đặt `B1_DEPLOYMENT=production` với cấu hình đó thì B1 dừng khi khởi động và liệt kê các mục nghiêm trọng. Kiểm thử chạy cả cấu
hình đã gia cố (không còn mục nào) và từng mục nghiêm trọng riêng lẻ.

## Thư viện và mã nguồn

| Công cụ | Kết quả |
|---|---|
| `pip-audit` 2.10.1, `requirements.txt` và `requirements-dev.txt` | Không có lỗ hổng đã công bố |
| `bandit` 1.9.4, `b1/`, `edge/` | Không có mục mức trung bình trở lên sau khi xem xét. Có 3 mục được đánh dấu bỏ qua kèm lý do: cổng MAVLink nghe mọi giao diện (chủ ý, chỉ mở trong vùng trung gian), ghép số dấu `?` trong truy vấn SQLite của phần mềm tại trạm (giá trị vẫn truyền bằng tham số). Còn 3 mục mức thấp: `xml.sax.saxutils.escape` dùng để thoát ký tự khi tạo PDF, không phải để đọc XML |
| SBOM CycloneDX | 35 thành phần |

CI chạy `pip-audit`, `bandit` mỗi PR và lưu SBOM.

## Tiêu đề an ninh HTTP

Qua cổng vào, `/portal/` có:

- `Content-Security-Policy: default-src 'self'; script-src 'self'; …; connect-src 'self' <bên cấp danh tính>; frame-ancestors 'none'`;
- `Strict-Transport-Security: max-age=31536000; includeSubDomains`;
- `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`.

Phản hồi API có `Cache-Control: no-store`.

Mở 5 trang qua cổng vào bằng Chromium, đã đăng nhập: `/portal/`, `/ops/`, `/ops/live`, `/ops/replay`, `/ops/reports`. Cả 5 trang
hiện đủ nội dung, không vi phạm CSP nào, không có lỗi trên console. Bản đồ trực tiếp vẫn nhận luồng sự kiện qua cổng vào.
