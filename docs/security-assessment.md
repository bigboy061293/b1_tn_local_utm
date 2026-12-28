# Chuẩn bị đánh giá an ninh thông tin (Mục 8.3)

Mục 8.3 yêu cầu đánh giá an ninh thông tin toàn hệ thống trước khi vận hành thật. Tài liệu này là hồ sơ đầu vào cho đơn vị
đánh giá:

- danh mục kiểm theo từng yêu cầu, ghi rõ phần nào B1 đã làm, phần nào thuộc hạ tầng, phần nào còn mở;
- ma trận cổng và luồng dữ liệu;
- cách tự kiểm lại.

Kết quả lần kiểm đầu trên bản sao số ở `docs/acceptance/step7-security.md`.

Ký hiệu cột "Trạng thái":

- **B1**: đã làm trong phần mềm B1, có kiểm thử.
- **Mẫu**: B1 có sẵn cấu hình mẫu trong kho mã. Đơn vị triển khai phải áp vào hạ tầng thật và kiểm lại.
- **Hạ tầng**: ngoài phần mềm B1, do đơn vị triển khai hoặc nhà cung cấp hạ tầng chịu trách nhiệm.
- **Mở**: chưa xong, ghi rõ việc còn thiếu.

## 1. Danh mục kiểm

### 1.1. Mã hoá khi truyền: TLS 1.3 hoặc IPsec

| # | Đường truyền | Cách làm | Trạng thái | Cách kiểm |
|---|---|---|---|---|
| T1 | Cán bộ, cổng khách hàng, API chỉ đọc → B1 | Cổng vào nginx cổng 443. Chỉ nhận TLS 1.3, có HSTS 1 năm, tắt session ticket | Mẫu (`deploy/ingress/`) | `tools/tls_check.py https://<máy>:443` |
| T2 | Telemetry I-07 HTTPS của khách | Cổng 8443: TLS 1.3, chứng chỉ khách do CA khách của hành lang cấp (CT-6) | Mẫu | `tools/tls_check.py … --mtls` |
| T3 | Telemetry I-07 MQTT 5 | Mosquitto cổng 8883: TLS 1.3, chứng chỉ hai chiều, ACL theo chuyến. Cầu nối của B1 tự ép TLS 1.3 và kiểm tên máy chủ | B1 + Mẫu (`deploy/mqtt/`) | `tools/tls_check.py mqtts://… --mtls`; `tests/test_security.py::test_mqtt_requires_tls13` |
| T4 | Telemetry MAVLink v2 UDP | Không có TLS. Ký bản tin MAVLink v2 theo từng chuyến. Chỉ mở trong vùng mạng trung gian; đường từ khách tới vùng đó phải đi IPsec hoặc mạng riêng | Hạ tầng | B1 tự cảnh báo `mavlink.zone` khi bật kênh này |
| T5 | Trạm RIS (I-06), phần mềm tại trạm → B1 | Cổng 9443: TLS 1.3, chứng chỉ trạm do CA trạm cấp (khác CA khách). Token trạm gắn mã trạm: trạm này không gửi thay trạm khác được | B1 + Mẫu | `tools/tls_check.py … --mtls`; kiểm thử trạm sai token → 403 |
| T6 | Thiết bị Network Remote ID (I-10) → B1 | Qua cổng 443. Mỗi yêu cầu ký bằng khoá riêng của thiết bị, khoá được Trưởng bộ phận duyệt | B1 | `tests/test_netrid.py` |
| T7 | B1 → CSDL PostgreSQL | `sslmode=verify-full` khi CSDL ở máy khác; hoặc IPsec trong vùng vận hành | Hạ tầng | B1 tự cảnh báo `db.tls` |
| T8 | B1 → bên cấp danh tính (OIDC, I-08) | Chỉ HTTPS. B1 dừng khởi động nếu issuer hoặc JWKS là `http://` | B1 | `auth.oidc_issuer.tls`, `auth.jwks_url.tls` |
| T9 | Sao lưu ra kho ngoài nơi đặt | restic qua HTTPS tới kho S3, dữ liệu mã hoá AES-256 trước khi gửi | Mẫu (`deploy/backup/`) | `docs/backup-restore.md` |
| T10 | Prometheus → `/metrics` | Token Bearer. Không mở `/metrics` qua cổng 443 | B1 + Mẫu | `tests/test_opsmon.py::test_metrics_token` |
| T11 | Đường truyền dẫn giữa trạm và trung tâm (L2) | mTLS hoặc IPsec trên thiết bị truyền dẫn | Hạ tầng | Nhà cung cấp L2 |

### 1.2. Mã hoá khi lưu: AES-256

| # | Dữ liệu | Cách làm | Trạng thái | Cách kiểm |
|---|---|---|---|---|
| S1 | CSDL vận hành, gồm dữ liệu cá nhân, telemetry, nhật ký kiểm toán, khoá ký MAVLink từng chuyến | Mã hoá cả ổ đĩa (LUKS2, `aes-xts-plain64`, khoá 512 bit, tức AES-256). PostgreSQL không có mã hoá theo bảng | Hạ tầng | `cryptsetup status <ổ>` |
| S2 | Kho gói hồ sơ chuyến bay | Như S1 khi là thư mục cục bộ; kho đối tượng thì bật mã hoá phía máy chủ AES-256 (D2) | Hạ tầng | |
| S3 | Kho sao lưu cục bộ | Như S1 | Hạ tầng | |
| S4 | Kho sao lưu ngoài nơi đặt | restic mã hoá AES-256 trước khi đẩy | Mẫu | `restic cat config` |
| S5 | Khoá ký B1 (ES256) | Lấy từ hệ thống quản lý khoá (L9), tệp quyền 600. Khi vận hành, B1 không tự tạo khoá và không khởi động nếu khoá đọc được bởi người khác | B1 | `keys.signing.*` |
| S6 | Video camera | Hệ thống camera | Hạ tầng | |

Ghi chú về S1: mã hoá cả ổ đĩa bảo vệ khi mất hoặc thải bỏ đĩa, không bảo vệ khi máy đang chạy bị xâm nhập. Khoá ký MAVLink
từng chuyến nằm trong CSDL dạng hex. Nếu đơn vị đánh giá yêu cầu, có thể mã hoá cột này bằng khoá từ L9 (mục Mở O4).

### 1.3. Phân đoạn mạng: tối thiểu 6 VLAN

| # | Yêu cầu | Trạng thái | Ghi chú |
|---|---|---|---|
| N1 | 6 VLAN: vận hành hành lang, công nghệ thông tin, vị trí thiết bị vô tuyến của khách, vùng trung gian nhận telemetry, camera, Wi-Fi khách và văn phòng | Hạ tầng | Mục 2 dưới đây ghi thành phần B1 nào nằm ở vùng nào, mở cổng nào |
| N2 | Mạng thiết bị của khách không định tuyến tới mạng vận hành và mạng công nghệ thông tin | Hạ tầng | Khách chỉ tới được cổng 8443 và 8883 ở vùng trung gian |
| N3 | Chỉ cổng vào gọi được B1 | Mẫu | Khi vận hành, không công bố cổng 8000 của B1. B1 chỉ tin tiêu đề TLS từ địa chỉ trong `B1_TRUSTED_PROXIES`, nên khách gọi thẳng B1 không tự khai được kết quả CT-6 |

### 1.4. Không giải mã nội dung điều khiển của khách

| # | Yêu cầu | Trạng thái | Ghi chú |
|---|---|---|---|
| C1 | Không giải mã đường điều khiển (C2) của khách | B1 (theo thiết kế) | B1 không nằm trên đường C2. B1 chỉ nhận telemetry khách tự gửi qua I-07 và chỉ số chất lượng đường truyền (`link`) trong telemetry |
| C2 | Chỉ đo chất lượng đường truyền | Hạ tầng | Giám sát phổ ở trạm RIS (L5) |

### 1.5. Thiết bị vô tuyến của khách bị xâm phạm

Quy trình bắt buộc: phát hiện → cô lập cổng mạng → cắt nguồn phát → quyết định an toàn bay ("quay về trước, cắt nguồn sau") →
giữ bằng chứng → báo cáo.

| Bước | Ai làm | B1 hỗ trợ | Trạng thái |
|---|---|---|---|
| Phát hiện | Giám sát phổ, hệ thống phát hiện xâm nhập mạng (hạ tầng); B1 thấy lệch Remote ID, mất telemetry, sai chứng chỉ | Cảnh báo `RID_MISMATCH`, `TELEMETRY_STALE`; nhật ký từ chối | B1 một phần, Hạ tầng |
| Quyết định an toàn bay (quay về trước) | Người trực điều hành | Thang dừng và lệnh RTL/LAND qua telemetry và Network Remote ID (bước 5), có xác nhận và thời hạn | B1 |
| Cô lập cổng mạng | Kỹ sư công nghệ thông tin trên thiết bị chuyển mạch | Chưa có kết nối tự động | Mở (O1) |
| Cắt nguồn phát | Nhân viên tại trạm | Không | Hạ tầng |
| Giữ bằng chứng | B1 tự động | Gói hồ sơ chuyến niêm phong SHA-256 có chữ ký; nhật ký kiểm toán nối chuỗi băm | B1 |
| Báo cáo | Trưởng bộ phận | Báo cáo sự cố, ký trong 10 phút (bước 5) | B1 |

### 1.6. Danh tính, quyền, nhật ký

| # | Yêu cầu | Trạng thái | Bằng chứng |
|---|---|---|---|
| A1 | Truy cập từ xa có MFA (Mục 1.1) | B1 | `B1_REQUIRE_MFA_ALL=true`. Khi vận hành, B1 không khởi động nếu chưa bật. Thao tác đặc quyền luôn đòi MFA (`docs/identity-and-audit.md`) |
| A2 | Quyền tối thiểu theo vai trò | B1 | Ma trận quyền; 52 thao tác ghi bị chặn với tài khoản chỉ đọc (AT-12) |
| A3 | Nhật ký kiểm toán không sửa được | B1 | Nối chuỗi SHA-256, `python -m b1.admin verify-audit`. Ứng dụng chạy bằng tài khoản CSDL riêng, chỉ INSERT, SELECT trên nhật ký (`python -m b1.admin db-setup --app-role <tài khoản>`, `B1_DB_MANAGE_SCHEMA=false`); khi vận hành, B1 không khởi động nếu tài khoản của nó là chủ sở hữu hoặc sửa được nhật ký. Mốc đầu chuỗi (`python -m b1.admin audit-anchor`) công bố hằng tháng ra ngoài B1, kiểm bằng `verify-audit --anchor SEQ:HASH`. Chạy nghiệm thu: `docs/acceptance/step8-at10.md` |
| A4 | Ký điện tử khi cho phép cất cánh, ký lệnh | B1 | ES256 có xác thực lại (`auth_time`), lệnh ký JWS |
| A5 | Token telemetry đúng phạm vi | B1 | `telemetry:write`; B1 không khởi động khi tắt kiểm này ở chế độ vận hành |
| A6 | Giới hạn tải | B1 + Mẫu | Gửi bù có hạn mức theo chuyến (429); cổng vào giới hạn 50 yêu cầu/giây mỗi địa chỉ ở cổng 443 |

### 1.7. Ứng dụng web

| # | Kiểm | Trạng thái | Ghi chú |
|---|---|---|---|
| W1 | Chống chèn mã (XSS) | B1 | CSP `script-src 'self'`, không có mã nội dòng; giao diện thoát ký tự mọi dữ liệu đưa vào HTML |
| W2 | Chống nhúng khung (clickjacking) | B1 | `frame-ancestors 'none'`, `X-Frame-Options: DENY` |
| W3 | Không lưu đệm dữ liệu nhạy cảm | B1 | `Cache-Control: no-store` cho mọi phản hồi trừ tệp tĩnh |
| W4 | Không lộ thông tin máy chủ | Mẫu | `server_tokens off` |
| W5 | CORS | B1 | Không bật CORS: chỉ giao diện cùng nguồn gọi được API bằng trình duyệt |
| W6 | Chèn SQL | B1 | Mọi truy vấn qua SQLAlchemy có tham số; bandit không có cảnh báo mức trung bình trở lên |
| W7 | Trang tài liệu API `/docs` | Mở (O3) | Tải mã từ CDN nên không gắn CSP. Đơn vị đánh giá quyết định có tắt ở cổng 443 không |

### 1.8. Chuỗi cung ứng phần mềm

| # | Kiểm | Trạng thái | Ghi chú |
|---|---|---|---|
| P1 | Thư viện không có lỗ hổng đã công bố | B1 | CI chạy `pip-audit` mỗi PR |
| P2 | Rà mã nguồn tĩnh | B1 | CI chạy `bandit -ll` mỗi PR |
| P3 | Danh mục thành phần phần mềm (SBOM) | B1 | CI xuất CycloneDX `sbom-b1` (35 thành phần, chưa tính ảnh nền) |
| P4 | Phiên bản cố định | B1 | `requirements.txt` ghim phiên bản; ảnh Docker ghim nhãn |
| P5 | Ảnh container chạy không phải root | B1 | `Dockerfile`: người dùng `b1` |
| P6 | Quét lỗ hổng ảnh container và hệ điều hành | Mở (O2) | Cần công cụ quét ảnh (Trivy hoặc tương đương) ở hạ tầng CI của đơn vị triển khai |

## 2. Ma trận cổng và luồng

| Thành phần | Vùng mạng | Nghe | Ai được gọi tới |
|---|---|---|---|
| Cổng vào nginx | Vùng trung gian (8443, 9443), vùng vận hành (443) | 443, 8443, 9443 | 443: cán bộ, khách (cổng khách hàng), tỉnh (API chỉ đọc), thiết bị Network Remote ID. 8443: thiết bị telemetry của khách có chứng chỉ. 9443: trạm RIS có chứng chỉ |
| Mosquitto | Vùng trung gian | 8883 | Khách có chứng chỉ; cầu nối của B1 |
| B1 API | Vùng vận hành | 8000 (nội bộ) | Chỉ cổng vào và Prometheus |
| B1 MAVLink | Vùng trung gian | UDP 14560 | Thiết bị của khách qua IPsec hoặc mạng riêng |
| PostgreSQL | Vùng vận hành | 5432 | Chỉ B1 và việc sao lưu |
| Prometheus, Alertmanager, Grafana | Vùng công nghệ thông tin | 9090, 9093, 3000 | Kỹ sư công nghệ thông tin |
| Bên cấp danh tính | Ngoài (I-08) hoặc vùng công nghệ thông tin | 443 | Trình duyệt, B1 |

## 3. Tự kiểm

1. Kiểm cấu hình B1 trên máy vận hành: `python -m b1.admin security-check`.
   - Mã thoát 1 khi còn mục nghiêm trọng.
   - Đặt `B1_DEPLOYMENT=production`, B1 sẽ không khởi động khi còn mục nghiêm trọng.
   - Chỉ số `b1_security_findings{level}` cho Prometheus biết số mục.
2. Kiểm từng cổng TLS:
   ```
   python tools/tls_check.py https://b1.<miền>:443 --ca ca.pem
   python tools/tls_check.py https://b1.<miền>:8443 --ca ca.pem --mtls --cert kh.pem --key kh.key --wrong-cert tram.pem --wrong-key tram.key
   python tools/tls_check.py https://b1.<miền>:9443 --ca ca.pem --mtls --cert tram.pem --key tram.key --wrong-cert kh.pem --wrong-key kh.key
   python tools/tls_check.py mqtts://mq.<miền>:8883 --ca ca.pem --mtls --cert kh.pem --key kh.key --wrong-cert tram.pem --wrong-key tram.key
   ```
3. Thư viện và mã nguồn: `pip-audit -r requirements.txt`, `bandit -q -r b1 edge -ll`. CI đã chạy hai lệnh này mỗi PR.
4. Mã hoá ổ đĩa: `cryptsetup status` trên máy CSDL, kho hồ sơ, kho sao lưu.

## 4. Việc còn mở

| # | Việc | Ai |
|---|---|---|
| O1 | Cô lập cổng mạng thiết bị khách bị xâm phạm: hiện làm tay trên thiết bị chuyển mạch. Có thể nối B1 với API thiết bị mạng khi chốt L2 | Hạ tầng, B1 |
| O2 | Quét lỗ hổng ảnh container và hệ điều hành | Đơn vị triển khai |
| O3 | Có tắt `/docs` ở cổng 443 khi vận hành không | Đơn vị đánh giá |
| O4 | Mã hoá cột khoá ký MAVLink trong CSDL bằng khoá từ L9, nếu đơn vị đánh giá yêu cầu thêm ngoài mã hoá ổ đĩa | B1 |
| O5 | ACL MQTT theo chuyến: hiện kỹ sư công nghệ thông tin cập nhật tệp ACL theo lịch đã duyệt. Nên để B1 tự sinh | B1 |
| O6 | Kiểm thử xâm nhập do đơn vị độc lập thực hiện trên hệ thống thật | Đơn vị đánh giá |
| O7 | CVE-2026-137940 (pillow 13.0.0, thư viện kéo theo của reportlab) chưa có bản vá; CI tạm bỏ qua riêng mã này (chủ kho đồng ý 28/12/2026). Lỗi chỉ xảy ra khi gọi `ImageMath`, B1 không gọi. Khi có bản vá: nâng pillow, bỏ `--ignore-vuln` trong CI | B1 |
