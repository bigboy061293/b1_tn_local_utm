# Trung tâm B1 trên một VPS (giai đoạn thí điểm)

Gói này dựng toàn bộ trung tâm B1 trên một máy chủ Ubuntu bằng một lệnh. Dùng cho thí điểm và bay thử. Khi vận hành chính
thức nên chuyển về trung tâm dữ liệu của tỉnh, hoặc tối thiểu tách hai máy (B1 + CSDL, DSS), xem mục cuối.

## Trên máy có gì

| Dịch vụ | Vùng | Cổng ra ngoài | Ghi chú |
|---|---|---|---|
| nginx (`b1-ingress`) | DMZ | 80, 443, 8443, 9443 | 443: cán bộ, khách, Keycloak `/idp`, DSS `dss.<miền>`. 8443: telemetry khách, chứng chỉ khách. 9443: trạm RIS, chứng chỉ trạm |
| Mosquitto (`b1-mosquitto`) | DMZ | 8883 | MQTT 5, TLS 1.3, chứng chỉ khách |
| B1 API (`b1-api`) | vận hành | UDP 14560 chỉ trên WireGuard | ảnh dựng từ `Dockerfile` của kho, chạy `B1_DEPLOYMENT=production` |
| PostgreSQL 17 + PostGIS (`b1-db`) | vận hành | không | B1 dùng tài khoản `b1_app` (không sửa được nhật ký); WAL lưu vào `/mnt/b1-backup` |
| Keycloak (`b1-keycloak`) | vận hành | 127.0.0.1:8180 | hai realm: `b1` (người dùng, trạm, thiết bị) và `utm` (máy chủ cấp quyền cho DSS, USS) |
| InterUSS DSS v0.24.0 + YugabyteDB (`b1-dss`, `b1-ybdb`) | vận hành | không (qua nginx) | kiểm token bằng khoá của realm `utm` |
| WireGuard `wg0` | máy chủ | UDP 51820 | đường hầm cho MAVLink của khách và quản trị |
| Prometheus, Alertmanager, Grafana, node-exporter (`b1-prometheus`, `b1-alertmanager`, `b1-grafana`, `b1-node-exporter`) | công nghệ thông tin | 127.0.0.1:9090, 9093, 3000 | đọc `/metrics` của B1 bằng `B1_METRICS_TOKEN` và số liệu máy (đĩa sắp đầy trong 24 giờ, RAM, swap, CPU: `deploy/vps/rules/host.yml`); bảng "Chỉ tiêu vận hành (Mục 8.1)"; giữ số liệu 90 ngày (`B1_PROM_RETENTION`) |

Tường lửa (ufw) chỉ mở 22, 80, 443, 8443, 9443, 8883 và UDP 51820.

## Chuẩn bị

- VPS Ubuntu 24.04 (hoặc 22.04), 8 vCPU, 16 GB RAM trở lên, SSD 200 GB, IPv4 tĩnh. Nên gắn thêm một ổ riêng vào
  `/mnt/b1-backup` (kho sao lưu cục bộ).
- Tên miền: hai bản ghi A, `<miền>` và `dss.<miền>`, trỏ về IP của VPS. Chưa có tên miền thì dùng `--self-signed`.
- Kho S3 ở nhà cung cấp khác cho bản sao lưu ngoài nơi đặt (có thể làm sau).

## Cài

```bash
sudo apt-get install -y git
sudo git clone https://github.com/bigboy061293/b1_tn_local_utm /opt/b1
sudo /opt/b1/deploy/vps/b1ctl.sh install --domain b1.vidu.vn --email it@vidu.vn
# chưa có tên miền:  sudo /opt/b1/deploy/vps/b1ctl.sh install --domain b1.thu.local --self-signed
```

Lệnh cài: Docker, WireGuard, ufw, certbot, restic; sinh mật khẩu và khoá vào `/etc/b1` (thư mục 711 để container đi qua được; `vps.env` và `secrets/` chỉ root đọc); dựng 3 CA nội bộ
(máy chủ MQTT, khách, trạm); xin chứng chỉ Let's Encrypt; khoá ký ES256 của B1; nạp realm Keycloak; chạy tất cả; in kết quả
`security-check` (phải là 0 mục nghiêm trọng). Thử trên máy sạch: khoảng 2 phút sau khi đã có ảnh Docker.

**Giữ một bản `/etc/b1/vps.env` và `/etc/b1/pki/` ngoài máy chủ** (két, ổ mã hoá). Mất là mất mật khẩu CSDL và CA.

## Sau khi cài

1. Tài khoản quản trị B1 đầu tiên (Kỹ sư CNTT):
   ```bash
   sudo /opt/b1/deploy/vps/b1ctl.sh admin-user ks-cntt "Nguyễn Văn A"
   ```
   In mật khẩu tạm. Lần đăng nhập đầu ở `https://<miền>/ops/`: đổi mật khẩu, cài mã OTP (Google Authenticator, Microsoft
   Authenticator…), rồi trang tự đăng nhập lại một lần để B1 thấy bước OTP. Mọi tài khoản người đều phải có OTP.
   Các vai trò khác cấp trong B1 (trang Tài khoản). Người khác tự đăng ký ở trang đăng nhập rồi gửi yêu cầu tài khoản B1.
2. Trạm RIS: `sudo b1ctl.sh station RIS-1` tạo `/etc/b1/out/RIS-1.tar.gz`: chứng chỉ trạm, tài khoản máy, `station.toml`
   đã điền địa chỉ. Chép sang máy trạm, giải nén vào `/etc/b1-edge`, chạy theo `docs/field-test-ris.md`.
3. Khách hàng gửi telemetry:
   - Lập hồ sơ khách trong B1 trước (có mã tổ chức).
   - `sudo b1ctl.sh customer kh-abc --org <mã tổ chức>` tạo gói chứng chỉ khách cho 8443 và MQTT 8883, kèm tài khoản máy
     có phạm vi `telemetry:write`.
   - MAVLink: `sudo b1ctl.sh wg-peer gcs-kh-abc` in cấu hình WireGuard (kèm mã QR) cho trạm điều khiển. Trạm gửi MAVLink v2
     tới `udp://10.8.0.1:14560`.
4. USS của khách: `sudo b1ctl.sh uss-client uss-kh-abc uss.kh-abc.vn` tạo tài khoản ở realm `utm`, có các phạm vi F3548 và
   F3411. USS đó gọi DSS ở `https://dss.<miền>`.
5. Sao lưu ra ngoài nơi đặt:
   ```bash
   sudo b1ctl.sh backup-setup --repo s3:https://s3.nha-cung-cap.vn/b1-backup --key-id AKIA… --secret-file /root/s3-secret
   ```
   Lịch: WAL liên tục, kho cục bộ ra S3 mỗi 5 phút, bản đầy đủ Chủ nhật, gia tăng hằng ngày (`deploy/backup`,
   `docs/backup-restore.md`). Giữ một bản `/etc/b1/restic.pass` ngoài máy chủ.

   **Làm ngay sau khi cài**, kể cả khi chưa có S3: PostgreSQL đẩy WAL vào `/mnt/b1-backup` mỗi phút (khoảng 5 GB/ngày
   trên máy ít tải) và chỉ được dọn khi có lịch sao lưu. Chưa có kho S3 thì chạy tạm `sudo b1ctl.sh backup-setup --local`:
   bản đầy đủ mỗi ngày, giữ 2 bản, WAL cũ hơn bị dọn (còn khoảng 2 ngày). Chế độ này không có bản ngoài máy; có S3 thì
   chạy lại lệnh với `--repo`.

## Vận hành hằng ngày

```bash
sudo b1ctl.sh status          # trạng thái dịch vụ, security-check, /readyz, DSS
sudo b1ctl.sh logs api        # nhật ký một dịch vụ
sudo b1ctl.sh update          # git pull (nếu là bản git), dựng lại ảnh, cài lại cron, chạy lại (db-setup tự cấp lại quyền sau nâng cấp lược đồ);
                              # cấu hình lưu trữ WAL đổi thì tự khởi động lại b1-db
sudo b1ctl.sh scheduling-run  # chạy kỳ xếp lịch ngay (cron tự gọi 16:00 giờ Việt Nam thứ 2–6)
sudo b1ctl.sh mfa off         # tạm cho đăng nhập chỉ bằng mật khẩu (giữ mã OTP đã cài); `mfa on` bật lại
sudo b1ctl.sh session long    # thử nghiệm: phiên 30 ngày, giữ qua lúc đóng trình duyệt (cả realm); `session default` trả lại 30 phút/10 giờ
ssh -L 8180:127.0.0.1:8180 <vps>   # rồi mở http://localhost:8180/idp/admin (tài khoản kcadmin trong vps.env)
ssh -L 3000:127.0.0.1:3000 <vps>   # rồi mở http://localhost:3000 (Grafana: admin / B1_GRAFANA_ADMIN_PASSWORD trong vps.env)
```

Cảnh báo hệ thống (B1 ngừng, chưa sẵn sàng, độ trễ vượt chỉ tiêu…) đi qua Alertmanager. Điền máy chủ thư và người nhận
vào `/etc/b1/monitoring/alertmanager.yml`, mật khẩu thư vào `/etc/b1/monitoring/smtp.pass`, rồi `sudo b1ctl.sh up`.
Cảnh báo an toàn bay không đi đường này: chúng hiện trên màn hình vận hành của B1.

Chứng chỉ Let's Encrypt tự gia hạn (`/etc/cron.d/b1-vps`). Mốc nhật ký truy vết đóng hằng tháng vào `/var/log/b1/audit-anchor.log`:
gửi giá trị này ra ngoài B1 (thư, văn bản) để sau kiểm được nhật ký không bị sửa.

Kỳ xếp lịch chạy 16:00 giờ Việt Nam thứ 2–6 (`/etc/cron.d/b1-vps`, kể cả ngày lễ), nhật ký ở
`/var/log/b1/scheduling.log`. Lỗi hoặc quá 74 giờ không chạy thì Prometheus báo `B1SchedulingRunFailed` / `B1SchedulingRunMissing`.

Khoá thông báo đẩy (VAPID) ở `/etc/b1/secrets/vapid.pem`, tạo một lần khi install hoặc update và giữ nguyên về sau:
đổi khoá thì mọi điện thoại đã đăng ký nhận thông báo đẩy phải đăng ký lại.

## Tài khoản người dùng

```bash
sudo b1ctl.sh user kh.a "Nhà khai thác A" --role customer_operator --org "Công ty A" --customer-profile operator
sudo b1ctl.sh user tp.hl "Trưởng bộ phận" --role corridor_head --org "Ban quản lý hành lang" --org-kind corridor
sudo b1ctl.sh test-users      # 12 tài khoản thử, mỗi vai trò ít nhất một
```

Tài khoản mới có mật khẩu ngẫu nhiên, ghi vào `/etc/b1/out/users.tsv` (chỉ root đọc). Khi MFA bật, người dùng cài OTP
ở lần đăng nhập đầu; khi `mfa off` thì không. Chạy lại lệnh `user` với tài khoản đã có chỉ thêm vai trò còn thiếu.
`--customer-profile` tạo luôn hồ sơ khách hàng để thử; khi vận hành thật, Trưởng bộ phận lập hồ sơ khách hàng.

| Tài khoản thử | Vai trò | Trang |
|---|---|---|
| tp.hanhlang | Trưởng bộ phận quản lý hành lang (corridor_head) | /ops/ |
| cb.antoan | Cán bộ an toàn bay trực ban (duty_safety_officer) | /ops/ |
| ks.vtm | Kỹ sư vô tuyến và mạng (radio_network_engineer) | /ops/ |
| ks.cntt | Kỹ sư công nghệ thông tin (it_engineer) | /ops/, /ops/accounts |
| ktv.baythu | Kỹ thuật viên bay thử (flight_test_technician) | /ops/ |
| dp.tamthap | Điều phối bay tầm thấp (low_altitude_coordination) | /ops/ |
| qp.giamsat, ca.giamsat | Bộ Quốc phòng, Bộ Công an (regulator, chỉ đọc) | /ops/ |
| kt.kiemtoan | Kiểm toán (auditor) | /ops/ |
| kh.khaithac, kh.khaithac2 | Nhà khai thác bay A, B (customer_operator) | /portal/ |
| kh.daotao | Trường đào tạo bay C (customer_training) | /portal/ |

## Giới hạn của bản một máy

- Ba vùng mạng chỉ tách bằng mạng Docker và tường lửa của máy, chưa phải VLAN riêng (Mục 8.3). Đơn vị đánh giá an ninh có
  thể không chấp nhận khi vận hành chính thức.
- Máy hỏng là mức suy giảm L3: trạm RIS vẫn ghi 72 giờ và gửi bù, mỗi khu bay có màn hình tối thiểu ở máy trạm.
  Khôi phục từ bản sao ngoài nơi đặt theo `docs/backup-restore.md`.
- DSS chạy YugabyteDB một nút: đủ cho thí điểm, vận hành chính thức nên 3 nút.
- ACL MQTT của khách đang cho đăng lên chủ đề của mọi chuyến (B1 vẫn kiểm chuyến, mã UAS, trạng thái). ACL theo chuyến
  là mục O5 trong `docs/security-assessment.md`.
- Cổng tỉnh (I-01) chưa có chứng chỉ máy khách nên chưa dùng được khi bắt buộc MFA: chờ định nghĩa I-01.
- Bản đồ vệ tinh lấy ảnh Esri qua Internet. Có máy chủ ảnh riêng thì đặt `B1_MAP_SATELLITE_URL` trong `/etc/b1/vps.env`.

## Tài khoản máy và MFA

Khi vận hành (`B1_REQUIRE_MFA_ALL=true`) mọi token phải có bước OTP. Trạm RIS và thiết bị telemetry của khách không nhập
được OTP: yếu tố thứ hai của chúng là chứng chỉ máy khách mà nginx đã kiểm ở cổng 9443, 8443. B1 chỉ chấp nhận khi
yêu cầu đến từ nginx (`B1_TRUSTED_PROXIES`), chứng chỉ hợp lệ và token là token máy (client credentials, không có phiên
đăng nhập của người). Tài khoản người vẫn luôn cần OTP.
