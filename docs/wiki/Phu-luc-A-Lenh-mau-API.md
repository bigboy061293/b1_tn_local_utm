<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# Phụ lục A. Lệnh mẫu cho thao tác qua API

← [9. Câu hỏi thường gặp](09-Cau-hoi-thuong-gap.md) · [Mục lục](Home.md#mục-lục) · [Phụ lục B. Thuật ngữ](Phu-luc-B-Thuat-ngu.md) →

Đặt `B1=https://<máy chủ B1>` và `TOKEN` là access token của người làm (có MFA với thao tác đặc quyền).

**Lấy TOKEN.** Token sống tối đa 1 giờ; hết hạn thì lấy lại.
- **Cách nhanh (cán bộ):** đăng nhập `/ops/` bằng trình duyệt (có mã OTP), mở công cụ nhà phát triển (F12), thẻ **Console**, gõ
  `copy(JSON.parse(sessionStorage.getItem("b1.ops.session")).access)` rồi dán vào lệnh `export TOKEN=…`. Với Cổng khách hàng
  dùng khoá `b1.portal.session`. Token là mật khẩu tạm thời: không gửi qua chat, thư, không lưu vào tệp dùng chung.
- **Cho máy, kịch bản tự động:** xin bên cấp danh tính (Keycloak của tỉnh) một client riêng có quyền cấp token, rồi lấy token theo
  luồng của client đó (ví dụ `POST <issuer>/protocol/openid-connect/token`). Tài khoản máy vẫn phải được Kỹ sư CNTT cấp trong B1.
- **Môi trường thử trên máy (không dùng khi vận hành):** `python tools/dev_token.py --sub <subject> --mfa` in token ký bằng khoá
  giả lập, B1 chạy với `B1_JWKS_FILE=.dev/jwks.json`.

```bash
H=(-H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json")

# Các thao tác hồ sơ dưới đây đã có trên màn hình Hồ sơ (/ops/registry); lệnh API để tự động hoá.
# Trưởng bộ phận: việc chờ (giấy tờ, thiết bị chưa xác nhận), yêu cầu đang chờ kèm hồ sơ còn thiếu
curl "${H[@]}" $B1/v1/registry/review
curl "${H[@]}" "$B1/v1/scheduling/requests?status=provisional,queued,partial&with_missing=true"
# Trưởng bộ phận: duyệt (xếp ngay) hoặc từ chối một yêu cầu
curl "${H[@]}" -X POST $B1/v1/scheduling/requests/<mã yêu cầu>/approve
curl "${H[@]}" -X POST $B1/v1/scheduling/requests/<mã yêu cầu>/reject -d '{"note":"Ngoài phạm vi đợt thử"}'

# Trưởng bộ phận: lập hồ sơ khách hàng (tổ chức và tài khoản do kỹ sư CNTT tạo trước)
curl "${H[@]}" -X POST $B1/v1/registry/customers -d '{"org_id":"<mã tổ chức>","name":"Công ty …","tier":"B"}'

# Trưởng bộ phận: xem giấy tờ chờ xác nhận, xác nhận hoặc từ chối
curl "${H[@]}" "$B1/v1/registry/documents?status=submitted"
curl "${H[@]}" -X POST $B1/v1/registry/documents/<mã giấy tờ>/verify -d '{"decision":"verified"}'
curl "${H[@]}" -X POST $B1/v1/registry/documents/<mã giấy tờ>/verify -d '{"decision":"rejected","note":"hết hạn"}'

# Trưởng bộ phận: xác nhận thiết bị quản lý hoạt động bay
curl "${H[@]}" -X POST $B1/v1/registry/aircraft/<mã phương tiện>/verify-device

# Kỹ thuật viên bay thử: ghi kết quả CT-1…CT-8 theo một biên bản
curl "${H[@]}" -X POST $B1/v1/registry/aircraft/<mã phương tiện>/conformance/batch \
  -d '{"tested_at":"2026-12-10T08:00:00+07:00","report_ref":"BB-CT-01","results":[{"test":"CT-1","passed":true},{"test":"CT-2","passed":true}]}'

# Trưởng bộ phận: lịch trực, chạy kỳ xếp lịch bằng tay, xem kết quả
curl "${H[@]}" -X POST $B1/v1/duty/shifts -d '{"user_id":"<mã người>","role":"corridor_head","starts_at":"…","ends_at":"…"}'
curl "${H[@]}" -X POST $B1/v1/scheduling/runs
curl "${H[@]}" $B1/v1/scheduling/runs/<mã kỳ>

# Cán bộ an toàn bay trực ban: cho phép cất cánh, xem bản ghi đã ký
curl "${H[@]}" -X POST $B1/v1/flights/<mã chuyến>/takeoff-clearance -d '{
  "weather":{"ok":true,"note":"gió 5 m/s"}, "ris_stations":{"ok":true,"note":"5/5 trạm L0"},
  "network":{"ok":true,"note":"cáp quang + 4G"}, "conformance_monitoring":{"ok":true,"note":"đang chạy"},
  "emergency_plan":{"ok":true,"note":"PA-KN-01"}, "confirm":true}'
curl "${H[@]}" $B1/v1/flights/<mã chuyến>/clearance

# Báo cáo tháng, đột xuất
curl "${H[@]}" -X POST $B1/v1/period-reports -d '{"kind":"monthly","month":"2026-12"}'
curl "${H[@]}" -X POST $B1/v1/period-reports/<mã>/sign -d '{"confirm":true}'
```

Tài liệu đầy đủ: `B1-tai-lieu-giao-dien-API-v0.2.0.pdf` hoặc `/docs` trên máy chủ B1.

---

← [9. Câu hỏi thường gặp](09-Cau-hoi-thuong-gap.md) · [Mục lục](Home.md#mục-lục) · [Phụ lục B. Thuật ngữ](Phu-luc-B-Thuat-ngu.md) →
