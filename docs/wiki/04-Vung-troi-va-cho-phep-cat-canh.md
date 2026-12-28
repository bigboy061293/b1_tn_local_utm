<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# 4. Trước chuyến bay (2): vùng trời và cho phép cất cánh

← [3. Trước chuyến bay (1): hồ sơ và đặt lịch](03-Ho-so-va-dat-lich.md) · [Mục lục](Home.md#mục-lục) · [5. Trong chuyến bay: theo dõi](05-Theo-doi-chuyen-bay.md) →

> ▶ **Video 2:** [02-vung-troi-va-cho-phep-cat-canh.mp4](../huong-dan-su-dung/video/02-vung-troi-va-cho-phep-cat-canh.mp4) · phụ đề [02-vung-troi-va-cho-phep-cat-canh.srt](../huong-dan-su-dung/video/02-vung-troi-va-cho-phep-cat-canh.srt)

### 4.1 Kích hoạt khối vùng trời (Trưởng bộ phận, `/ops/`)

Trạng thái một đợt kích hoạt: **Đã lập → Đã hiệp đồng → Đang kích hoạt → Đã đóng** (hoặc Đã huỷ, Hiệp đồng không đồng ý).
Bản đồ tô màu: xanh đang kích hoạt, vàng đã hiệp đồng chờ kích hoạt, xám chưa kích hoạt, đỏ rào địa lý cứng. Màu đổi trong
chưa tới 1 giây sau thao tác.

1. **Lập kế hoạch.** "Lập theo lịch đã xếp" (chọn ngày) gom mọi chuyến đã xếp trong ngày theo khối và khung giờ; hoặc "Lập thủ
   công" một khối, một khoảng giờ. Hai kế hoạch còn hiệu lực không được trùng giờ trên một khối. Kế hoạch chụp lại tầng độ cao
   (mặc định 20–150 m so với mặt đất, chờ D3) và danh sách chuyến.
2. **Gói dữ liệu.** Bấm "Gói dữ liệu" để xem và tải: văn bản (đưa thẳng vào công văn hiệp đồng), GeoJSON, ED-269. Ba dạng cùng một
   mã băm SHA-256.
3. **Ghi hiệp đồng.** Sau khi gửi gói cho cơ quan điều hành bay, bấm "Ghi hiệp đồng": kết quả (đồng ý / không đồng ý), số công văn
   hoặc số điện, cơ quan và người hiệp đồng, ghi chú. Kết quả gắn với mã băm của đúng gói đã gửi; gói đổi sau đó thì phải gửi lại.
4. **Kích hoạt** sau khi hiệp đồng đồng ý, sớm nhất 60 phút trước giờ bắt đầu. Rào địa lý theo ranh khối đang kích hoạt tự áp
   dụng; **B1 không có cách nào tắt rào địa lý**.
5. **Đóng khối** khi đã hạ cánh hết ([Mục 8.2](08-Sau-chuyen-bay.md#82-đóng-khối)). Huỷ, đóng đều phải bấm lần thứ hai trong 4 giây để xác nhận.

![Trang vận hành Vùng trời](../huong-dan-su-dung/img/ops-vung-troi.jpg)

![Gói dữ liệu kích hoạt](../huong-dan-su-dung/img/ops-goi-du-lieu.jpg)

![Khối 1 đã kích hoạt](../huong-dan-su-dung/img/ops-kich-hoat.jpg)

### 4.2 Ý định bay và xung đột với USS khác (ASTM F3548)

B1 là USS (nhà cung cấp dịch vụ UTM) của hành lang trên DSS InterUSS. Mỗi chuyến đã xếp lịch trong 72 giờ tới được B1 gửi lên
DSS thành **ý định bay** (mỗi khối một Volume4D); chuyến được cho phép hoặc đang bay thì ý định "Activated", hạ cánh hoặc huỷ thì
xoá. Việc này tự động, cán bộ không phải thao tác.

**Xung đột chiến lược.** Trước khi gửi, B1 lấy ý định của các USS khác trong vùng và kiểm giao nhau 4 chiều. Nếu giao với ý định
có độ ưu tiên **bằng hoặc cao hơn**, B1 không gửi, mở cảnh báo **`USS_CONFLICT`** cho chuyến và ghi nhật ký. Khi đó điều kiện
**`USS_INTENT`** chặn cho phép cất cánh (chuyến không được kích hoạt khi chưa có ý định được chấp nhận). Cách xử lý:

1. Xem cảnh báo `USS_CONFLICT` trên bản đồ trực tiếp: chuyến, khối, khung giờ.
2. Liên hệ bên USS kia (qua Bộ phận điều phối bay tầm thấp) để một bên dời; hoặc dời chuyến của B1 sang khung khác.
3. Khi hết xung đột, B1 tự gửi ý định và tự đóng cảnh báo; cho phép cất cánh lại như thường.

Khi chuyến đang bay lệch vào vùng dự phòng, ý định chuyển **Nonconforming**; vượt ranh hoặc mất liên lạc thì **Contingent**
(thêm vùng bán kính 300 m quanh phương tiện) để USS khác biết. Phần này cần DSS thật hoặc DSS thử nghiệm InterUSS nên không có
trong video; đã kiểm bằng bộ `uss_qualifier` (33/35 yêu cầu F3548 đạt, 0 trượt).

### 4.3 Cho phép cất cánh (Cán bộ an toàn bay trực ban hoặc Trưởng bộ phận)

Gọi `POST /v1/flights/{id}/takeoff-clearance` ([Phụ lục A](Phu-luc-A-Lenh-mau-API.md)) với **danh [mục 5](05-Theo-doi-chuyen-bay.md) mục**, mỗi mục "đạt" kèm ghi chú, và xác nhận:

| Mục | Kiểm gì |
|---|---|
| Thời tiết | Trong giới hạn của phương tiện trên đoạn tuyến, lớp độ cao (B1 hiện thời tiết đo tại trạm; dự báo "không bay" chặn) |
| Trạm RIS | Trạm trên tuyến hoạt động |
| Mạng | Mạng, đường truyền và lớp lưu lượng an toàn sẵn sàng |
| Giám sát tuân thủ | Đang chạy cho chuyến |
| Phương án khẩn nguy | Đã sẵn sàng |

B1 tự kiểm thêm và trả **409** kèm danh sách nếu thiếu: `WINDOW` (từ 30 phút trước giờ bắt đầu đến trước giờ kết thúc),
`BLOCKS_ACTIVE` (mọi khối của chuyến đang kích hoạt phủ trọn khung giờ), `ON_DUTY` (Trưởng bộ phận đang có ca trực), `CHECKLIST`,
`SIGNER_REAUTH` (đăng nhập lại trong 10 phút), `NOT_STOPPED` (không có lệnh dừng cấp 2, 3 trong phạm vi), `WEATHER`, `USS_INTENT`,
`DOSSIER` (hồ sơ của chuyến còn đủ: giấy tờ, bảo hiểm, thiết bị, CT-1…8, khách không bị tạm ngừng).
Đủ điều kiện thì B1 lập bản ghi cho phép và **ký điện tử** (JWS ES256); ai cũng kiểm được bằng khoá công khai ở
`/v1/signing-keys`. Chuyến chuyển "đã cho phép"; khi phương tiện bật động cơ và gửi telemetry, chuyến chuyển "đang bay".

![Cho phép cất cánh bị từ chối: thiếu một mục kiểm tra](../huong-dan-su-dung/img/api-cho-phep-409.jpg)

![Chuyến vừa cất cánh trên bản đồ trực tiếp](../huong-dan-su-dung/img/live-cat-canh.jpg)

---

← [3. Trước chuyến bay (1): hồ sơ và đặt lịch](03-Ho-so-va-dat-lich.md) · [Mục lục](Home.md#mục-lục) · [5. Trong chuyến bay: theo dõi](05-Theo-doi-chuyen-bay.md) →
