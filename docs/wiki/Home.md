<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# Wiki hướng dẫn sử dụng B1

Hệ thống đăng ký và quản lý bay tầm thấp cấp tỉnh cho hành lang thử nghiệm phương tiện bay không người lái Tây Ninh.

| | |
|---|---|
| Phiên bản tài liệu | 1.1, ngày 20/12/2026 (bổ sung đăng ký tài khoản, màn hình Hồ sơ, bay khu vực, bản đồ trực tiếp kiểu ATC, lấy token) |
| Áp dụng cho | B1 phiên bản đầu tiên (v1), nhánh `main` từ ngày 20/12/2026 |
| Đối tượng | Khách hàng (nhà khai thác bay, bộ phận đào tạo), Trưởng bộ phận quản lý hành lang, Cán bộ an toàn bay trực ban, Kỹ thuật viên bay thử, cơ quan quản lý (chỉ đọc), kỹ sư công nghệ thông tin |
| Video kèm theo | 6 video, mỗi video 1–3 phút (tổng khoảng 11 phút), phụ đề tiếng Việt, trong thư mục `video/` (xem [Mục 1.3](#13-danh-sách-video)) |

> **Bốn tuyên bố cố định** luôn hiện ở đầu mọi màn hình B1 và không tắt được:
> B1 không thay thế hệ thống quản lý bay quốc gia; B1 không phải sản phẩm tin tức hàng không, không thay AIP, NOTAM;
> "phê duyệt" trên B1 là phê duyệt lịch bay nội bộ, không phải phép bay; hệ thống chỉ nhận biết giao thông hợp tác,
> không phát hiện phương tiện bay không hợp tác.


> Bản đọc liền một tệp: [docs/huong-dan-su-dung/README.md](../huong-dan-su-dung/README.md). Video: thư mục [docs/huong-dan-su-dung/video/](../huong-dan-su-dung/video/).

## Mục lục

- [1. Đọc tài liệu này thế nào](Home.md)
  - [1.1 Quy trình một chuyến bay trên B1](Home.md#11-quy-trình-một-chuyến-bay-trên-b1)
  - [1.2 Màn hình của B1](Home.md#12-màn-hình-của-b1)
  - [1.3 Danh sách video](Home.md#13-danh-sách-video)
- [2. Vai trò và quyền](02-Vai-tro-va-quyen.md)
- [3. Trước chuyến bay (1): hồ sơ và đặt lịch](03-Ho-so-va-dat-lich.md)
  - [3.1 Tài khoản và hồ sơ khách hàng (Người dùng mới, Kỹ sư CNTT, Trưởng bộ phận)](03-Ho-so-va-dat-lich.md#31-tài-khoản-và-hồ-sơ-khách-hàng-người-dùng-mới-kỹ-sư-cntt-trưởng-bộ-phận)
  - [3.2 Khai phương tiện bay và người điều khiển (Khách hàng)](03-Ho-so-va-dat-lich.md#32-khai-phương-tiện-bay-và-người-điều-khiển-khách-hàng)
  - [3.3 Nộp giấy tờ (Khách hàng) và xác nhận (Trưởng bộ phận)](03-Ho-so-va-dat-lich.md#33-nộp-giấy-tờ-khách-hàng-và-xác-nhận-trưởng-bộ-phận)
  - [3.4 Đặt lịch bay (Khách hàng)](03-Ho-so-va-dat-lich.md#34-đặt-lịch-bay-khách-hàng)
  - [3.5 Kỳ xếp lịch và xung đột lịch](03-Ho-so-va-dat-lich.md#35-kỳ-xếp-lịch-và-xung-đột-lịch)
  - [3.6 Bay khu vực ngoài hành lang (Khách hàng, Trưởng bộ phận)](03-Ho-so-va-dat-lich.md#36-bay-khu-vực-ngoài-hành-lang-khách-hàng-trưởng-bộ-phận)
- [4. Trước chuyến bay (2): vùng trời và cho phép cất cánh](04-Vung-troi-va-cho-phep-cat-canh.md)
  - [4.1 Kích hoạt khối vùng trời (Trưởng bộ phận, `/ops/`)](04-Vung-troi-va-cho-phep-cat-canh.md#41-kích-hoạt-khối-vùng-trời-trưởng-bộ-phận-ops)
  - [4.2 Ý định bay và xung đột với USS khác (ASTM F3548)](04-Vung-troi-va-cho-phep-cat-canh.md#42-ý-định-bay-và-xung-đột-với-uss-khác-astm-f3548)
  - [4.3 Cho phép cất cánh (Cán bộ an toàn bay trực ban hoặc Trưởng bộ phận)](04-Vung-troi-va-cho-phep-cat-canh.md#43-cho-phép-cất-cánh-cán-bộ-an-toàn-bay-trực-ban-hoặc-trưởng-bộ-phận)
- [5. Trong chuyến bay: theo dõi](05-Theo-doi-chuyen-bay.md)
  - [5.1 Bản đồ trực tiếp `/ops/live`](05-Theo-doi-chuyen-bay.md#51-bản-đồ-trực-tiếp-opslive)
  - [5.2 Xử lý cảnh báo](05-Theo-doi-chuyen-bay.md#52-xử-lý-cảnh-báo)
  - [5.3 Tài khoản chỉ đọc](05-Theo-doi-chuyen-bay.md#53-tài-khoản-chỉ-đọc)
- [6. Xử lý xung đột và tình huống bất thường](06-Xu-ly-xung-dot-va-bat-thuong.md)
  - [6.1 Rào địa lý: sắp chạm ranh, vượt ranh](06-Xu-ly-xung-dot-va-bat-thuong.md#61-rào-địa-lý-sắp-chạm-ranh-vượt-ranh)
  - [6.2 Lệnh tới phương tiện](06-Xu-ly-xung-dot-va-bat-thuong.md#62-lệnh-tới-phương-tiện)
  - [6.3 Thang dừng 3 cấp](06-Xu-ly-xung-dot-va-bat-thuong.md#63-thang-dừng-3-cấp)
  - [6.4 Báo cáo sự cố](06-Xu-ly-xung-dot-va-bat-thuong.md#64-báo-cáo-sự-cố)
  - [6.5 Nhiệm vụ an ninh – quốc phòng](06-Xu-ly-xung-dot-va-bat-thuong.md#65-nhiệm-vụ-an-ninh--quốc-phòng)
  - [6.6 Tóm tắt: xung đột nào, xử lý ở đâu](06-Xu-ly-xung-dot-va-bat-thuong.md#66-tóm-tắt-xung-đột-nào-xử-lý-ở-đâu)
- [7. Suy giảm hệ thống](07-Suy-giam-he-thong.md)
- [8. Sau chuyến bay](08-Sau-chuyen-bay.md)
  - [8.1 Hạ cánh](08-Sau-chuyen-bay.md#81-hạ-cánh)
  - [8.2 Đóng khối](08-Sau-chuyen-bay.md#82-đóng-khối)
  - [8.3 Gói hồ sơ chuyến bay](08-Sau-chuyen-bay.md#83-gói-hồ-sơ-chuyến-bay)
  - [8.4 Báo cáo kết quả bay thử (`/ops/reports`)](08-Sau-chuyen-bay.md#84-báo-cáo-kết-quả-bay-thử-opsreports)
  - [8.5 Phát lại (`/ops/replay`)](08-Sau-chuyen-bay.md#85-phát-lại-opsreplay)
  - [8.6 Báo cáo tháng, báo cáo đột xuất](08-Sau-chuyen-bay.md#86-báo-cáo-tháng-báo-cáo-đột-xuất)
- [9. Câu hỏi thường gặp](09-Cau-hoi-thuong-gap.md)
- [Phụ lục A. Lệnh mẫu cho thao tác qua API](Phu-luc-A-Lenh-mau-API.md)
- [Phụ lục B. Thuật ngữ](Phu-luc-B-Thuat-ngu.md)
- [Phụ lục C. Giới hạn của bản hiện tại](Phu-luc-C-Gioi-han.md)
- [Phụ lục D. Quay lại video](Phu-luc-D-Quay-lai-video.md)

# 1. Đọc tài liệu này thế nào

[Mục lục](Home.md#mục-lục) · [2. Vai trò và quyền](02-Vai-tro-va-quyen.md) →


### 1.1 Quy trình một chuyến bay trên B1

| Bước | Việc | Ai làm | Ở đâu | Mục | Video |
|---|---|---|---|---|---|
| 0 | Xin cấp tài khoản; Kỹ sư CNTT duyệt, chọn vai trò | Người dùng mới, Kỹ sư CNTT | `/portal/register`, `/ops/accounts` | 3.1 | — |
| 1 | Lập hồ sơ khách hàng; khách khai phương tiện, người điều khiển, nộp giấy tờ; cán bộ xác nhận, ghi CT-1…8 | Trưởng bộ phận, Khách hàng, Kỹ thuật viên | Cổng khách hàng, `/ops/registry` | 3.1–3.3 | 1 |
| 2 | Đặt lịch (trong hành lang, hoặc bay khu vực ngoài hành lang), nhận số thứ tự (tạm hoặc chính thức) | Khách hàng | Cổng khách hàng | 3.4, 3.6 | 1 |
| 3 | Trưởng bộ phận duyệt (xếp ngay) hoặc từ chối yêu cầu; yêu cầu chưa duyệt được kỳ xếp lịch 16:00 xếp; xác nhận lần cuối T − 3 | Trưởng bộ phận, B1 tự động | `/ops/registry`, tự động | 3.3, 3.5 | 1 |
| 4 | Lập kế hoạch kích hoạt khối, gửi gói dữ liệu, ghi hiệp đồng, kích hoạt | Trưởng bộ phận | `/ops/` | 4.1 | 2 |
| 5 | Công bố ý định bay, kiểm xung đột với USS khác | B1 tự động | DSS | 4.2 | — |
| 6 | Cho phép cất cánh (danh [mục 5](05-Theo-doi-chuyen-bay.md) mục, ký điện tử) | Cán bộ an toàn bay trực ban | API | 4.3 | 2 |
| 7 | Theo dõi chuyến, xử lý cảnh báo | Cán bộ an toàn bay trực ban | `/ops/live` | 5 | 3 |
| 8 | Xử lý bất thường: rào địa lý, thang dừng, báo cáo sự cố, nhiệm vụ an ninh – quốc phòng | Cán bộ trực, Trưởng bộ phận | `/ops/live` | 6 | 4 |
| 9 | Xử lý suy giảm trạm RIS L1–L4 | Cán bộ trực | `/ops/live` | 7 | 5 |
| 10 | Hạ cánh, đóng khối, gói hồ sơ, báo cáo kết quả bay thử, phát lại | Cán bộ trực, Trưởng bộ phận | `/ops/`, `/ops/reports`, `/ops/replay` | 8 | 6 |

### 1.2 Màn hình của B1

| Địa chỉ | Tên | Ai dùng |
|---|---|---|
| `/` | Trang chủ: chọn vai trò **Khách hàng** hoặc **Người quản lý** rồi đăng nhập | Mọi người dùng |
| `/portal/` | Cổng khách hàng: tổng quan, đặt lịch bay, bay khu vực, yêu cầu của tôi, phương tiện bay, người điều khiển, giấy tờ | Khách hàng |
| `/portal/register` | Xin cấp tài khoản B1 (sau khi đã đăng nhập ở bên cấp danh tính) | Mọi người dùng mới |
| `/ops/` | Vận hành – Vùng trời: bản đồ khối, kế hoạch kích hoạt, gói dữ liệu, hiệp đồng, kích hoạt, đóng khối | Trưởng bộ phận (thao tác); cán bộ, cơ quan quản lý (xem) |
| `/ops/registry` | Vận hành – Hồ sơ: yêu cầu bay đang chờ và hồ sơ còn thiếu, duyệt hoặc từ chối yêu cầu, xác nhận giấy tờ và thiết bị, hồ sơ khách hàng, kết quả CT-1…8 | Trưởng bộ phận, Kỹ thuật viên bay thử (thao tác); cán bộ, cơ quan quản lý (xem) |
| `/ops/live` | Bản đồ trực tiếp kiểu màn hình ATC: chuyến đang bay, cảnh báo, thang dừng, lệnh tới phương tiện, nhiệm vụ an ninh – quốc phòng, báo cáo sự cố, trạm RIS | Cán bộ an toàn bay trực ban, Trưởng bộ phận (thao tác); cơ quan quản lý (xem) |
| `/ops/area` | Bay khu vực: vùng ngoài hành lang đã xếp lịch, chuyến đang bay trên ảnh vệ tinh | Cán bộ, cơ quan quản lý |
| `/ops/accounts` | Tài khoản: duyệt yêu cầu cấp tài khoản, rà soát tài khoản | Kỹ sư CNTT |
| `/ops/replay` | Phát lại chuyến bay từ gói hồ sơ đã niêm phong | Cán bộ, cơ quan quản lý |
| `/ops/reports` | Báo cáo kết quả bay thử: viết, lưu nháp, ký, tải PDF | Kỹ thuật viên bay thử, Trưởng bộ phận (ký) |
| `/docs` | Tài liệu API (OpenAPI) | Kỹ sư, bên kết nối |

**Chọn vai trò rồi đăng nhập.** Mở trang chủ (`/`), bấm **Đăng nhập khách hàng** hoặc **Đăng nhập quản lý** (cán bộ bộ phận quản lý
hành lang, kỹ thuật viên, cơ quan quản lý), rồi nhập tên đăng nhập và mật khẩu của tài khoản tương ứng. Khách hàng vào Cổng khách hàng,
người quản lý vào trang Vùng trời. Chọn nhầm vai trò thì B1 báo và có nút sang đúng trang. Đăng xuất đưa về trang chủ.

![Trang chủ, chọn vai trò](../huong-dan-su-dung/img/trang-chu.jpg)

**Tài khoản và xác thực.** Mọi màn hình đăng nhập qua bên cấp danh tính của tỉnh (OIDC, I-08). Tài khoản phải được cấp trong B1 và gắn vai
trò. Thao tác đặc quyền của cán bộ (xác nhận giấy tờ, xếp lịch, kích hoạt khối, cho phép cất cánh, lệnh dừng, ký) cần xác thực
đa yếu tố (MFA); ký cho phép cất cánh, ký báo cáo sự cố còn cần **đăng nhập lại trong 10 phút gần nhất**. Tài khoản chưa có MFA
chỉ xem được, trang báo rõ "chỉ xem, không thao tác được".

**Thao tác chưa có giao diện.** Lập hồ sơ khách hàng, xác nhận giấy tờ, thiết bị và ghi CT-1…8 nay làm trên màn hình
**Hồ sơ** (`/ops/registry`, [Mục 3.3](03-Ho-so-va-dat-lich.md#33-nộp-giấy-tờ-khách-hàng-và-xác-nhận-trưởng-bộ-phận)). Còn hai việc của cán bộ làm qua API (có tài liệu tại `/docs`): chạy kỳ xếp lịch bằng tay và
cho phép cất cánh, cùng lịch trực. Trong video (quay trước khi có màn hình Hồ sơ), các bước này hiện bằng bảng **"Thao tác qua
API"** với yêu cầu và phản hồi thật của B1. Lệnh mẫu và cách lấy token ở [Phụ lục A](Phu-luc-A-Lenh-mau-API.md).

### 1.3 Danh sách video

| # | Video | Nội dung | Vai trò |
|---|---|---|---|
| 1 | [`01-dang-ky-va-dat-lich.mp4`](../huong-dan-su-dung/video/01-dang-ky-va-dat-lich.mp4) ([phụ đề](../huong-dan-su-dung/video/01-dang-ky-va-dat-lich.srt)) | Khai phương tiện, người điều khiển, nộp giấy tờ, đặt lịch, số tạm và số chính thức, cán bộ xác nhận hồ sơ, xung đột lịch và kỳ xếp lịch, thông báo | Khách hàng, Trưởng bộ phận |
| 2 | [`02-vung-troi-va-cho-phep-cat-canh.mp4`](../huong-dan-su-dung/video/02-vung-troi-va-cho-phep-cat-canh.mp4) ([phụ đề](../huong-dan-su-dung/video/02-vung-troi-va-cho-phep-cat-canh.srt)) | Lập kế hoạch kích hoạt khối, gói dữ liệu, ghi hiệp đồng, kích hoạt; cho phép cất cánh bị từ chối và được chấp nhận; chuyến xuất hiện trên bản đồ | Trưởng bộ phận, Cán bộ an toàn bay trực ban |
| 3 | [`03-theo-doi-chuyen-bay.mp4`](../huong-dan-su-dung/video/03-theo-doi-chuyen-bay.mp4) ([phụ đề](../huong-dan-su-dung/video/03-theo-doi-chuyen-bay.srt)) | Bản đồ trực tiếp; tàu bay có người lái tới gần; Remote ID lạ; lệch tuyến; xác nhận và đóng cảnh báo; tài khoản chỉ đọc | Cán bộ an toàn bay trực ban, cơ quan quản lý |
| 4 | [`04-xu-ly-xung-dot-va-bat-thuong.mp4`](../huong-dan-su-dung/video/04-xu-ly-xung-dot-va-bat-thuong.mp4) ([phụ đề](../huong-dan-su-dung/video/04-xu-ly-xung-dot-va-bat-thuong.srt)) | Sắp chạm ranh, vượt ranh và lệnh hạ cánh tự động; thang dừng cấp 1 và cấp 2; gỡ dừng có văn bản; ký báo cáo sự cố; nhiệm vụ an ninh – quốc phòng | Cán bộ an toàn bay trực ban, Trưởng bộ phận |
| 5 | [`05-suy-giam-he-thong.mp4`](../huong-dan-su-dung/video/05-suy-giam-he-thong.mp4) ([phụ đề](../huong-dan-su-dung/video/05-suy-giam-he-thong.srt)) | Trạm RIS chuyển 4G/5G (L1), chạy lưu điện (L4), mất trạm (L2) và khoá xếp lịch; phục hồi | Cán bộ an toàn bay trực ban |
| 6 | [`06-ket-thuc-chuyen-va-bao-cao.mp4`](../huong-dan-su-dung/video/06-ket-thuc-chuyen-va-bao-cao.mp4) ([phụ đề](../huong-dan-su-dung/video/06-ket-thuc-chuyen-va-bao-cao.srt)) | Hạ cánh, đóng khối, báo cáo kết quả bay thử (viết, ký), phát lại chuyến bay | Cán bộ trực, Trưởng bộ phận |

Video quay trên **bản sao số** (máy chủ B1 thật, 5 trạm RIS ảo, phương tiện bay mô phỏng gửi telemetry, nhận và thi hành lệnh
thật). Tên người, công ty, số văn bản trong video là dữ liệu giả. Mỗi video có tệp phụ đề `.srt` cùng tên.

---

[Mục lục](Home.md#mục-lục) · [2. Vai trò và quyền](02-Vai-tro-va-quyen.md) →
