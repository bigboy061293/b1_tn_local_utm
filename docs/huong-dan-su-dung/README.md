# Hướng dẫn sử dụng B1

Hệ thống đăng ký và quản lý bay tầm thấp cấp tỉnh cho hành lang thử nghiệm phương tiện bay không người lái Tây Ninh.

| | |
|---|---|
| Phiên bản tài liệu | 1.1, ngày 20/12/2026 (bổ sung đăng ký tài khoản, màn hình Hồ sơ, bay khu vực, bản đồ trực tiếp kiểu ATC, lấy token) |
| Áp dụng cho | B1 phiên bản đầu tiên (v1), nhánh `main` từ ngày 20/12/2026 |
| Đối tượng | Khách hàng (nhà khai thác bay, bộ phận đào tạo), Trưởng bộ phận quản lý hành lang, Cán bộ an toàn bay trực ban, Kỹ thuật viên bay thử, cơ quan quản lý (chỉ đọc), kỹ sư công nghệ thông tin |
| Video kèm theo | 6 video, mỗi video 1–3 phút (tổng khoảng 11 phút), phụ đề tiếng Việt, trong thư mục `video/` (xem Mục 1.3) |

> **Phạm vi của B1** (vẫn áp dụng, nhưng không còn hiện trên giao diện web):
> B1 không thay thế hệ thống quản lý bay quốc gia; B1 không phải sản phẩm tin tức hàng không, không thay AIP, NOTAM;
> "phê duyệt" trên B1 là phê duyệt lịch bay nội bộ, không phải phép bay; hệ thống chỉ nhận biết giao thông hợp tác,
> không phát hiện phương tiện bay không hợp tác.

## 1. Đọc tài liệu này thế nào

### 1.1 Quy trình một chuyến bay trên B1

| Bước | Việc | Ai làm | Ở đâu | Mục | Video |
|---|---|---|---|---|---|
| 0 | Xin cấp tài khoản; Kỹ sư CNTT duyệt, chọn vai trò | Người dùng mới, Kỹ sư CNTT | `/portal/register`, `/ops/accounts` | 3.1 | — |
| 1 | Lập hồ sơ khách hàng; khách khai phương tiện, người điều khiển, nộp giấy tờ; cán bộ xác nhận, ghi CT-1…8 | Trưởng bộ phận, Khách hàng, Kỹ thuật viên | Cổng khách hàng, `/ops/registry` | 3.1–3.3 | 1 |
| 2 | Đặt lịch (trong hành lang, hoặc bay khu vực ngoài hành lang), nhận số thứ tự (tạm hoặc chính thức) | Khách hàng | Cổng khách hàng | 3.4, 3.6 | 1 |
| 3 | Trưởng bộ phận duyệt (xếp ngay) hoặc từ chối yêu cầu; yêu cầu chưa duyệt được kỳ xếp lịch 16:00 xếp; xác nhận lần cuối T − 3 | Trưởng bộ phận, B1 tự động | `/ops/registry`, tự động | 3.3, 3.5 | 1 |
| 4 | Lập kế hoạch kích hoạt khối, gửi gói dữ liệu, ghi hiệp đồng, kích hoạt | Trưởng bộ phận | `/ops/` | 4.1 | 2 |
| 5 | Công bố ý định bay, kiểm xung đột với USS khác | B1 tự động | DSS | 4.2 | — |
| 6 | Cho phép cất cánh (danh mục 5 mục, ký điện tử) | Cán bộ an toàn bay trực ban | API | 4.3 | 2 |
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

![Trang chủ, chọn vai trò](img/trang-chu.jpg)

**Tài khoản và xác thực.** Mọi màn hình đăng nhập qua bên cấp danh tính của tỉnh (OIDC, I-08). Tài khoản phải được cấp trong B1 và gắn vai
trò. Thao tác đặc quyền của cán bộ (xác nhận giấy tờ, xếp lịch, kích hoạt khối, cho phép cất cánh, lệnh dừng, ký) cần xác thực
đa yếu tố (MFA); ký cho phép cất cánh, ký báo cáo sự cố còn cần **đăng nhập lại trong 10 phút gần nhất**. Tài khoản chưa có MFA
chỉ xem được, trang báo rõ "chỉ xem, không thao tác được".

**Thao tác chưa có giao diện.** Lập hồ sơ khách hàng, xác nhận giấy tờ, thiết bị và ghi CT-1…8 nay làm trên màn hình
**Hồ sơ** (`/ops/registry`, Mục 3.3). Còn hai việc của cán bộ làm qua API (có tài liệu tại `/docs`): chạy kỳ xếp lịch bằng tay và
cho phép cất cánh, cùng lịch trực. Trong video (quay trước khi có màn hình Hồ sơ), các bước này hiện bằng bảng **"Thao tác qua
API"** với yêu cầu và phản hồi thật của B1. Lệnh mẫu và cách lấy token ở Phụ lục A.

### 1.3 Danh sách video

| # | Video | Nội dung | Vai trò |
|---|---|---|---|
| 1 | `01-dang-ky-va-dat-lich.mp4` | Khai phương tiện, người điều khiển, nộp giấy tờ, đặt lịch, số tạm và số chính thức, cán bộ xác nhận hồ sơ, xung đột lịch và kỳ xếp lịch, thông báo | Khách hàng, Trưởng bộ phận |
| 2 | `02-vung-troi-va-cho-phep-cat-canh.mp4` | Lập kế hoạch kích hoạt khối, gói dữ liệu, ghi hiệp đồng, kích hoạt; cho phép cất cánh bị từ chối và được chấp nhận; chuyến xuất hiện trên bản đồ | Trưởng bộ phận, Cán bộ an toàn bay trực ban |
| 3 | `03-theo-doi-chuyen-bay.mp4` | Bản đồ trực tiếp; tàu bay có người lái tới gần; Remote ID lạ; lệch tuyến; xác nhận và đóng cảnh báo; tài khoản chỉ đọc | Cán bộ an toàn bay trực ban, cơ quan quản lý |
| 4 | `04-xu-ly-xung-dot-va-bat-thuong.mp4` | Sắp chạm ranh, vượt ranh và lệnh hạ cánh tự động; thang dừng cấp 1 và cấp 2; gỡ dừng có văn bản; ký báo cáo sự cố; nhiệm vụ an ninh – quốc phòng | Cán bộ an toàn bay trực ban, Trưởng bộ phận |
| 5 | `05-suy-giam-he-thong.mp4` | Trạm RIS chuyển 4G/5G (L1), chạy lưu điện (L4), mất trạm (L2) và khoá xếp lịch; phục hồi | Cán bộ an toàn bay trực ban |
| 6 | `06-ket-thuc-chuyen-va-bao-cao.mp4` | Hạ cánh, đóng khối, báo cáo kết quả bay thử (viết, ký), phát lại chuyến bay | Cán bộ trực, Trưởng bộ phận |

Video quay trên **bản sao số** (máy chủ B1 thật, 5 trạm RIS ảo, phương tiện bay mô phỏng gửi telemetry, nhận và thi hành lệnh
thật). Tên người, công ty, số văn bản trong video là dữ liệu giả. Mỗi video có tệp phụ đề `.srt` cùng tên.

## 2. Vai trò và quyền

| Vai trò | Làm được gì trên B1 |
|---|---|
| **Khách hàng** (nhà khai thác bay, bộ phận đào tạo) | Khai phương tiện, người điều khiển; nộp giấy tờ; đặt lịch, theo dõi, huỷ yêu cầu; nhận thông báo; gửi telemetry, nhận lệnh qua trạm điều khiển (I-07). Chỉ thấy hồ sơ của mình |
| **Trưởng bộ phận quản lý hành lang** | Lập, duyệt hồ sơ khách hàng, đặt hạng A/B/C; xác nhận giấy tờ và thiết bị; chạy xếp lịch, sửa thông số xếp lịch; lập kế hoạch, hiệp đồng, kích hoạt, đóng khối; lập lịch trực; cho phép cất cánh; lệnh dừng; kích hoạt nhiệm vụ an ninh – quốc phòng; ký báo cáo kết quả bay thử, báo cáo tháng |
| **Cán bộ an toàn bay trực ban** | Cho phép cất cánh; xác nhận, đóng cảnh báo; lệnh dừng 3 cấp, gỡ dừng; ký báo cáo sự cố |
| **Kỹ thuật viên bay thử** | Ghi kết quả CT-1…8 (màn hình Hồ sơ, thẻ "Kết quả CT-1…8"); viết báo cáo kết quả bay thử (không ký) |
| **Kỹ sư vô tuyến và mạng, Kỹ sư CNTT** | Xem; kỹ sư CNTT duyệt yêu cầu cấp tài khoản, chọn vai trò, quản lý tài khoản (`/ops/accounts`), xem nhật ký kiểm toán, giám sát hệ thống |
| **Cơ quan quản lý** (Bộ Quốc phòng, Bộ Công an, Ban công tác liên ngành), **Kiểm toán**, **Bộ phận điều phối bay tầm thấp** | Chỉ đọc: bản đồ, cảnh báo, chuyến, phát lại, báo cáo, API chỉ đọc I-03. Mọi nút thao tác bị ẩn, mọi lệnh ghi bị từ chối |

Cho phép cất cánh, lệnh dừng, nhiệm vụ đòi người làm **đang trong ca trực** (lịch trực do Trưởng bộ phận lập:
`POST /v1/duty/shifts`, tối đa 24 giờ một ca). Mọi thao tác ghi vào **nhật ký kiểm toán** có chuỗi mã băm, không sửa được.

## 3. Trước chuyến bay (1): hồ sơ và đặt lịch · Video 1

### 3.1 Tài khoản và hồ sơ khách hàng (Người dùng mới, Kỹ sư CNTT, Trưởng bộ phận)

**Bước 1. Xin cấp tài khoản (người dùng mới).** Mọi người dùng, khách hàng hay cán bộ, có tài khoản ở bên cấp danh tính của tỉnh
trước. Mở trang chủ (`/`), chọn vai trò và đăng nhập lần đầu, B1 báo chưa có tài khoản và hiện nút **Gửi yêu cầu cấp
tài khoản**, dẫn tới `/portal/register`. Điền họ tên, đơn vị công tác, thư điện tử, điện thoại, chọn vai trò xin cấp và ghi công
việc cần làm trên B1, bấm **Gửi yêu cầu**. Trang hiện trạng thái yêu cầu (đang chờ duyệt, đã duyệt, bị từ chối kèm lý do); khi chờ,
người gửi rút yêu cầu được. Gửi yêu cầu không tự cho quyền gì.

![Xin cấp tài khoản B1](img/tk-dang-ky.jpg)

**Bước 2. Duyệt tài khoản (Kỹ sư CNTT, `/ops/accounts`, cần MFA).** Thẻ **Chờ duyệt** liệt kê yêu cầu kèm người đăng ký, đơn vị tự
khai, vai trò xin, lý do; dòng "đăng nhập không MFA" nếu người gửi chưa bật xác thực đa yếu tố. Bấm **Duyệt…**: bỏ bớt vai trò nếu
không cần, chọn đơn vị (hoặc **+ Thêm đơn vị mới…**), đặt ngày hết hạn (bắt buộc với khách hàng, gợi ý 90 ngày). Tài khoản khách
hàng phải gắn với đơn vị loại "Khách hàng". Bấm **Từ chối…** thì phải ghi lý do; người gửi đọc được. Thẻ **Đã xử lý** và **Tài
khoản** để rà soát.

![Kỹ sư CNTT duyệt yêu cầu cấp tài khoản](img/tk-duyet.jpg)

**Bước 3. Lập hồ sơ khách hàng (Trưởng bộ phận, `/ops/registry`, thẻ "Khách hàng").** Bấm **Lập hồ sơ khách hàng…**, chọn tổ
chức (chỉ hiện tổ chức khách hàng chưa có hồ sơ), sửa tên nếu cần, nhập mã định danh thống nhất (nếu có), chọn hạng A/B/C (dùng khi
trùng khung) và loại (nhà khai thác bay, bộ phận đào tạo). Trong hồ sơ khách hàng, Trưởng bộ phận đổi hạng (áp cho cả yêu cầu đang chờ) hoặc
**Tạm ngừng khách hàng**: phải ghi lý do, khách nhận thông báo và thấy lý do trên mọi trang của Cổng. Khách tạm ngừng vẫn xem được
hồ sơ nhưng không nộp được yêu cầu, giấy tờ mới; chuyến đã xếp giữ lịch nhưng không được cất cánh. Khách chưa có hồ sơ thì Cổng báo "Tài khoản cần được bộ phận quản lý hành
lang cấp và gắn với khách hàng". Hồ sơ gửi từ cổng đăng ký bay của tỉnh (I-01) với khách chưa có trong B1 bị từ chối
`CUSTOMER_UNKNOWN`, không tự tạo.

![Cổng khách hàng: trang tổng quan](img/portal-tong-quan.jpg)

### 3.2 Khai phương tiện bay và người điều khiển (Khách hàng)

1. Vào **Phương tiện bay**, điền biểu mẫu "Thêm phương tiện": UAS ID (số sê-ri ANSI/CTA-2063-A), số đăng ký Việt Nam, mẫu,
   khối lượng cất cánh tối đa (kg), tốc độ lớn nhất (m/s), mã thiết bị quản lý hoạt động bay, phiên bản phần mềm bay tự động
   và cấu hình vô tuyến; đánh dấu "Đang thử nghiệm" nếu đúng. Bấm **Thêm**.
   UAS ID chỉ gồm chữ cái không dấu và chữ số (4 ký tự mã hãng, 1 ký tự độ dài, rồi số máy; ví dụ `1581F5FHD000000001AB`); B1
   viết hoa, bỏ dấu cách, và báo "cần kiểm lại" khi số không đúng dạng ANSI/CTA-2063-A. UAS ID và số đăng ký chỉ khai được
   cho một máy. Khối lượng và "Đang thử nghiệm" quyết định giấy tờ phải nộp, Trưởng bộ phận đối chiếu với máy thật.
   Khai nhầm hoặc quên mã thiết bị thì bấm **Sửa…**. Không bay máy đó nữa thì bấm **Ngừng dùng** (huỷ các yêu cầu bay còn chờ của máy
   trước); hồ sơ và lịch sử vẫn giữ, bấm **Dùng lại** để đặt lịch tiếp. UAS ID không sửa được: khai nhầm thì ngừng dùng rồi khai lại.
2. Nút **Tra I-02** đối chiếu số đăng ký với cơ sở dữ liệu của Bộ Công an (khi có kết nối). Khớp sê-ri, còn hiệu lực thì giấy
   chứng nhận đăng ký được xác nhận tự động.
3. Vào **Người điều khiển**, nhập họ tên và mã định danh thống nhất (mỗi mã một người), bấm **Thêm**.

> **Chú ý:** đổi phiên bản phần mềm bay tự động hoặc cấu hình vô tuyến sau khi đã thử CT-1…8 làm mọi kết quả thử cũ mất hiệu
> lực; phải thử lại trước khi đặt lịch.

![Thêm phương tiện bay](img/portal-phuong-tien.jpg)

### 3.3 Nộp giấy tờ (Khách hàng) và xác nhận (Trưởng bộ phận)

Vào **Giấy tờ**, chọn loại, chọn giấy tờ của ai (ô **Của** chỉ hiện đúng đối tượng của loại đã chọn), nhập số và thời hạn hiệu
lực, bấm **Nộp**. Giấy tờ ở trạng thái "Đã nộp, chờ xác nhận" tới khi Trưởng bộ phận xác nhận. Giấy bị từ chối thì khách nhận thông
báo, và lý do hiện ngay dưới trạng thái. B1 không nhận giấy đã hết hạn, giấy có ngày hết hạn trước ngày bắt đầu, giấy sai chủ.

| Nhóm | Loại giấy tờ | Của | Cần khi |
|---|---|---|---|
| Phương tiện | Giấy chứng nhận đăng ký hoặc đăng ký tạm thời | Phương tiện | Luôn luôn |
| Phương tiện | Giấy xác nhận tình trạng kỹ thuật | Phương tiện | Phương tiện đang thử nghiệm |
| Người điều khiển | Giấy phép người điều khiển | Người điều khiển | Bay ngoài tầm nhìn hoặc phương tiện từ 2 kg |
| Phép và bảo hiểm | Giấy phép thử nghiệm hoặc phép bay | Khách hàng (mọi phương tiện) hoặc một phương tiện | Luôn luôn, phải có ngay khi đặt lịch |
| Phép và bảo hiểm | Bảo hiểm | Khách hàng (mọi phương tiện) hoặc một phương tiện | Phải có trước ngày bay 3 ngày làm việc; bay sớm hơn thế thì phải có ngay khi đặt lịch |

![Năm giấy tờ đã nộp, chờ xác nhận](img/portal-giay-to.jpg)

**Trưởng bộ phận làm gì khi có yêu cầu bay mới.** Yêu cầu đủ hồ sơ nhận số chính thức; yêu cầu thiếu hồ sơ nhận số tạm `TAM-…`
và chờ bổ sung. Trên màn hình **Hồ sơ** (`/ops/registry`, cần MFA để thao tác), Trưởng bộ phận làm cho hồ sơ đủ, rồi **duyệt**
(xếp lịch ngay) hoặc **từ chối** yêu cầu. Yêu cầu không được duyệt tay vẫn được kỳ xếp lịch 16:00 tự xếp (Mục 3.5).

1. Thẻ **Việc cần làm**, bảng **Yêu cầu bay đang chờ**: mỗi yêu cầu số tạm hoặc đang chờ xếp, kèm khách hàng, phương tiện, khung
   bay, khối và cột **Hồ sơ còn thiếu** (yêu cầu xếp theo thứ tự ưu tiên của kỳ xếp lịch; cùng quy tắc kỳ xếp lịch dùng, mã ở bảng Mục 3.4). Cột ghi "Đủ" thì duyệt được (bước 6).
   Mục còn thiếu được chia theo người phải làm:
   - **Chờ mở lại khách hàng (đang tạm ngừng)**: Trưởng bộ phận mở lại ở hồ sơ khách hàng thì mục này mới hết.
   - **Chờ bạn xác nhận (đã nộp, đã khai)**: khách đã nộp giấy tờ hoặc đã khai thiết bị; Trưởng bộ phận làm ở bước 2, 3.
   - **Chờ Kỹ thuật viên bay thử ghi CT**: bước 4.
   - **Chờ khách nộp hoặc khai bổ sung**: Trưởng bộ phận chưa làm được gì, chờ khách (khách thấy cùng danh sách trên Cổng). Khi
     không có mục nào chờ Trưởng bộ phận, cột ghi "Chưa có việc cho Trưởng bộ phận lúc này".

   Bảng tự cập nhật mỗi 30 giây khi khách nộp thêm hoặc Kỹ thuật viên ghi CT (trừ lúc đang mở hộp thoại). Nhãn "miễn giấy tờ theo
   khai báo" nghĩa là khách khỏi nộp một giấy chỉ vì tự khai khối lượng hoặc trạng thái thử nghiệm: đối chiếu máy thật trước khi duyệt.
   Nút **Duyệt…** luôn hiện; khi hồ sơ còn thiếu, nút bị làm mờ, kèm dòng "Còn thiếu hồ sơ, chưa duyệt được".
2. Nút **Xác nhận hồ sơ (n)…** ở cột "Hồ sơ còn thiếu" mở mọi giấy tờ và thiết bị đang chờ của yêu cầu đó trên một màn hình: đối
   chiếu, đánh dấu từng mục đúng, bấm một lần. Muốn từ chối một giấy, hoặc ghi phạm vi bay, thì dùng bảng **Giấy tờ chờ xác nhận**: bấm **Xem và xác nhận…**, đối chiếu số, hiệu lực, chủ giấy tờ, tệp đính kèm với bản khách gửi;
   bấm **Xác nhận đúng**, hoặc **Từ chối** kèm lý do (khách đọc được, nộp lại). Với giấy phép bay, giấy phép thử nghiệm, ghi hoặc sửa
   **phạm vi được phép bay** theo bản giấy phép (cần cho bay khu vực, Mục 3.6). Giấy hết hạn, hoặc số đăng ký đã xác nhận cho máy khác,
   thì B1 không cho xác nhận.
3. Bảng **Thiết bị quản lý hoạt động bay chưa xác nhận**: đối chiếu thiết bị thật hoặc giấy tờ thiết bị, bấm **Xác nhận thiết
   bị…**; nút **Tra I-02** tra số đăng ký (khớp thì tự tạo giấy chứng nhận đăng ký đã xác nhận, và xác nhận thiết bị nếu khớp).
   Một mã thiết bị đã xác nhận cho máy khác thì không xác nhận lần nữa được.
4. Thiếu **Kết quả CT** thì báo Kỹ thuật viên bay thử. Kỹ thuật viên mở thẻ **Kết quả CT-1…8**, chọn phương tiện, xem từng bài
   (lần gần nhất, đạt hay không, hiệu lực đến, cấu hình lúc thử; bài cũ báo "đã đổi cấu hình" khi khách đổi phần mềm, vô tuyến),
   rồi **Ghi kết quả**: thời điểm thử (trong 12 tháng gần đây), số biên bản (bắt buộc), đạt hay không cho từng bài trong biên bản, ghi
   một lần cho cả 8 bài. Ghi nhầm thì mở **Mọi lần ghi**, bấm **Ghi nhầm…** và nêu lý do: lần ghi đó không còn được tính nhưng vẫn
   giữ trong lịch sử. Kết quả hiệu lực 12 tháng, và phải còn hiệu lực tới khi bay xong. Phiên kiểm tra chính thức
   (`/v1/ct-sessions`, official) tự ghi kết quả, không cần ghi tay.
5. Hồ sơ vừa đủ thì số tạm tự đổi thành số chính thức và khách nhận thông báo; không phải bấm gì. Nút **Kiểm lại hồ sơ** trên Cổng
   vẫn dùng được khi khách muốn kiểm ngay. Số tạm đã quá hạn bổ sung thì không duyệt được, khách nộp yêu cầu mới.
   Khách khai **nhóm ưu tiên 1 hoặc 2** phải nêu căn cứ. Nhóm khách khai được tính ngay; căn cứ không đúng
   thì bấm **Đổi nhóm…**, khách nhận thông báo.
6. **Duyệt.** Khi hồ sơ đủ, nút **Duyệt…** bấm được. Hộp thoại nhắc lại khách, phương tiện, khối và các khung sẽ xếp, và
   liệt kê **yêu cầu khác đang chờ cùng khung** (ưu tiên cao hơn hay thấp hơn) cùng hạn phải có bảo hiểm nếu còn thiếu; bấm **Duyệt và
   xếp lịch**. B1 kiểm lại hồ sơ (số tạm đủ thì lên số chính thức) rồi **xếp ngay** từng khung còn chờ, kể cả khung ngày mai sau
   giờ chốt hay khung chiều nay chưa tới giờ, theo cùng giới hạn của kỳ 16:00: khối đang mở, **1 chuyến mỗi khối, 2 chuyến toàn
   hành lang mỗi khung**, nhiệm vụ an ninh – quốc phòng, trạm RIS, vùng bay khu vực. Khung còn chỗ thành "Đã xếp lịch", có chuyến
   bay chờ cho phép cất cánh, khách nhận thông báo; khung đã có chuyến khác thì "Không xếp được" kèm lý do. **Ai duyệt trước được
   khung trước**: duyệt không xét nhóm ưu tiên, hạng khách, và không đẩy lịch đã xếp của người khác. Hồ sơ chưa đủ thì B1 từ chối
   duyệt và nêu mục còn thiếu.
   Khách đã đủ **số khung tối đa trong tuần** thì khung vượt mức không xếp được. Mức này và danh sách **ngày nghỉ** (không tính vào các hạn 3 ngày làm việc) sửa ở thẻ **Cài đặt
   xếp lịch**: khởi điểm 8 trên 20 khung mỗi khối mỗi tuần, hạ xuống khi ước tính nhiều khách tham gia, nâng lên khi ít khách; không
   đặt được mức cả tuần.
7. **Từ chối.** Nút **Từ chối…** có ở mọi yêu cầu đang chờ; phải ghi lý do (ít nhất 5 ký tự). Yêu cầu chuyển "Bị từ chối", các
   khung chưa bay bị huỷ (khung đã bay giữ nguyên; có chuyến đã được cho phép cất cánh hoặc đang bay thì chưa từ chối được), khách nhận thông báo kèm lý do; lý do hiện trong "Lịch sử chặn" trên Cổng. Khách muốn bay thì nộp yêu
   cầu mới.

Bấm một dòng yêu cầu để mở **hồ sơ khách hàng**: phương tiện (thiết bị, số bài CT còn hiệu lực trên 8), người điều khiển, mọi giấy
tờ và trạng thái, các **yêu cầu bay chưa bay xong**. Trưởng bộ phận sửa sai ở đây: **Rút lại xác nhận…** một giấy tờ, **Rút xác nhận
thiết bị…**, **Từ chối…** hoặc **Huỷ lịch…** một yêu cầu; mỗi việc phải ghi lý do và khách nhận thông báo. Cán bộ khác và cơ quan quản lý mở được màn hình này nhưng chỉ xem.

![Màn hình Hồ sơ: yêu cầu đang chờ và hồ sơ còn thiếu, giấy tờ và thiết bị chờ xác nhận](img/hs-viec-can-lam.jpg)

![Hồ sơ còn thiếu chia theo người phải làm; nút Duyệt mờ khi còn thiếu](img/hs-con-thieu.jpg)

![Duyệt yêu cầu: xếp lịch ngay](img/hs-duyet-yeu-cau.jpg)

![Xem và xác nhận một giấy tờ](img/hs-xac-nhan-giay-to.jpg)

![Hồ sơ một khách hàng](img/hs-khach-hang.jpg)

![Kỹ thuật viên bay thử ghi kết quả CT-1…8](img/hs-ct.jpg)

### 3.4 Đặt lịch bay (Khách hàng)

1. Vào **Đặt lịch bay**. Chọn phương tiện, người điều khiển, nhóm ưu tiên (1–4, theo Phụ lục 05), hình thức bay (trong hay ngoài
   tầm nhìn), các khối (khối chưa mở bị khoá; 6 tháng đầu chỉ Khối 1). Nhóm 1, 2 phải nêu căn cứ (ít nhất 5 ký tự; gọi API mà thiếu
   thì bị từ chối).
   Nhóm bạn khai được tính ngay; Trưởng bộ phận đổi được nếu căn cứ không đúng.
2. Chọn ngày bắt đầu (từ ngày sớm nhất còn xếp được đến 60 ngày tới) và số ngày (tối đa 5 ngày liên tục). **Giờ chốt:** kỳ xếp
   lịch tự động chạy 16:00 thứ Hai đến thứ Sáu, kể cả ngày lễ, và chỉ xếp khung từ ngày hôm sau. Đặt sau 16:00, hoặc vào thứ Bảy, Chủ nhật,
   thì khung "ngày mai" không còn kỳ nào xếp; Cổng báo điều này và chỉ cho chọn từ ngày sớm nhất còn xếp được (ví dụ đặt tối thứ
   Sáu hoặc Chủ nhật thì sớm nhất là thứ Ba). Gọi API với khung sớm hơn thì yêu cầu vẫn được nhận nhưng phản hồi có cảnh báo
   `AFTER_CUTOFF`, và khung đó thành "Đã qua khung" (`SLOT_PASSED`) nếu Trưởng bộ phận không chạy kỳ xếp lịch bằng tay.
3. Trong bảng khung bay, mỗi ngày có 4 khung 2 giờ (06:00, 08:30, 13:30, 16:00, giá trị đề xuất). Bấm ô **Còn trống** để chọn;
   ô **Đã kín** là khối đã xếp cho người khác, **Kín (bay khu vực)** là vùng bay khu vực đã chiếm khối trong giờ đó; dòng nhỏ "n đang chờ" cho biết số yêu cầu khác đang chờ khung đó. Mỗi khách giữ tối đa 8 khung
   mỗi tuần trên một khối (Trưởng bộ phận chỉnh được), tính cả yêu cầu đang chờ; vượt mức hoặc khung vừa kín thì B1 từ chối khi gửi.
4. Cổng **xem trước điều kiện hồ sơ** cho các ngày đã chọn:
   - đủ: "Hồ sơ đủ điều kiện… Yêu cầu sẽ nhận số thứ tự chính thức";
   - thiếu: liệt kê từng mục thiếu. Vẫn gửi được; yêu cầu nhận **số tạm** `TAM-…` và giữ **số thứ tự** tối đa 3 ngày làm việc để
     bổ sung, không muộn hơn kỳ xếp lịch cuối trước ngày bay. **Khung bay chưa được giữ**: người khác có thể được xếp trước;
   - nhắc hạn phải có bảo hiểm, và báo khi phương tiện hoặc người điều khiển đã có yêu cầu khác trùng giờ.
5. Bấm **Gửi yêu cầu**. B1 ghi thời điểm đến tới từng giây; số chính thức có dạng `HL-YYYYMMDD-NNNN`.

![Đặt lịch: bảng khung bay và xem trước điều kiện hồ sơ](img/portal-dat-lich.jpg)

![Đặt lịch vào Chủ nhật: Cổng báo giờ chốt, sớm nhất thứ Ba](img/portal-dat-lich-sau-gio-chot.jpg)

**Theo dõi yêu cầu.** Mục **Yêu cầu của tôi** liệt kê số thứ tự, khối, trạng thái. Bấm một dòng để xem chi tiết: trạng thái
và vị trí chờ của từng khung (chỉ đếm người tranh đúng khung đó), hồ sơ đang thiếu, lý do không xếp được, và **Lịch sử chặn** (từng quy tắc chưa đạt, ở giai đoạn nào).
Khi đã bổ sung hồ sơ, bấm **Kiểm lại hồ sơ**: đủ thì số tạm đổi thành số chính thức và **giữ nguyên thời điểm đến**; số tạm cũ vẫn
hiện bên dưới số mới. Quá hạn
bổ sung thì yêu cầu hết hiệu lực. Nút **Bỏ khung này** bỏ một khung và giữ các khung khác; nút **Huỷ yêu cầu** huỷ mọi khung chưa bay; chuyến đã được cho phép cất cánh hoặc đang bay thì liên
hệ cán bộ trực ban. Yêu cầu đang chờ mà hồ sơ hỏng thì khách được báo ngay.

![Chi tiết yêu cầu có số tạm và lịch sử chặn](img/portal-lich-su-chan.jpg)

| Mã chặn | Nghĩa |
|---|---|
| `OWNERSHIP` | Phương tiện, người điều khiển không thuộc khách hàng đang hoạt động |
| `REGISTRATION` | Thiếu giấy chứng nhận đăng ký hoặc đăng ký tạm thời còn hiệu lực |
| `TECHNICAL_STATUS` | Phương tiện đang thử nghiệm thiếu giấy xác nhận tình trạng kỹ thuật |
| `PILOT_LICENCE` | Người điều khiển thiếu giấy phép |
| `FLIGHT_MGMT_DEVICE` | Thiếu thiết bị quản lý hoạt động bay đã xác nhận |
| `PERMIT` | Thiếu giấy phép thử nghiệm hoặc phép bay (chặn ngay khi nộp) |
| `CONFORMANCE` | Chưa đạt đủ CT-1…CT-8 còn hiệu lực với cấu hình hiện tại |
| `INSURANCE` | Thiếu bảo hiểm còn hiệu lực (kiểm khi ngày bay còn từ 3 ngày làm việc trở xuống) |
| `PERMIT_SCOPE` | Bay khu vực: chưa có giấy phép đã xác nhận ghi phạm vi bao trọn vùng, trần, giờ (Mục 3.6) |

### 3.5 Kỳ xếp lịch và xung đột lịch

**Kỳ xếp lịch 16:00** thứ Hai đến thứ Sáu, kể cả ngày lễ (tự chạy; Trưởng bộ phận chạy tay được bằng `POST /v1/scheduling/runs`) xếp mọi yêu cầu
chưa được duyệt tay. Yêu cầu Trưởng bộ phận đã duyệt (Mục 3.3, bước 6) được xếp ngay lúc duyệt, kỳ 16:00 không xếp lại; khung đã
xếp bằng duyệt chiếm chỗ như mọi khung đã xếp khác.

1. Kiểm lại mọi số tạm và yêu cầu đang chờ; thiếu thì chặn và ghi lý do.
2. Xếp theo thứ tự: **nhóm ưu tiên → quyền đặt lại còn hạn → hạng khách hàng A, B, C → thời điểm đến**.
3. Giới hạn: chỉ khối đang mở; **mỗi khối 1 chuyến mỗi khung; toàn hành lang tối đa 2 chuyến mỗi khung**; một phương tiện hoặc
   một người điều khiển không có hai chuyến cùng giờ, kể cả một chuyến hành lang và một chuyến bay khu vực.
4. Khung được xếp tạo chuyến bay ở trạng thái "đã xếp lịch", chờ cho phép cất cánh. Mọi quyết định và lý do được lưu kèm mã băm
   đầu vào để giải trình.

Khi hai yêu cầu tranh cùng khung, yêu cầu đứng sau theo thứ tự trên nhận "Không xếp được" với lý do; các khung khác của yêu cầu
vẫn được xếp nếu còn chỗ (trạng thái "Xếp được một phần"). B1 **không đẩy** lịch đã xếp: yêu cầu ưu tiên cao đến sau không lấy
lại khung đã xếp cho người khác; chỉ nhiệm vụ an ninh – quốc phòng mới huỷ hàng loạt (Mục 6.5).

| Lý do không xếp được | Nghĩa | Khách nên làm |
|---|---|---|
| Khối đã xếp cho yêu cầu khác (`BLOCK_TAKEN`) | Yêu cầu khác đứng trước theo thứ tự xếp, hoặc được duyệt trước | Chọn khung, ngày khác |
| Đã đủ số khung tối đa trong tuần (`QUOTA`) | Khách đã giữ đủ mức mỗi tuần trên khối này | Chọn tuần khác, hoặc bỏ bớt yêu cầu khác |
| Hành lang đủ 2 chuyến (`CORRIDOR_FULL`) | Đã có 2 chuyến trong khung trên toàn hành lang | Chọn khung khác |
| Phương tiện, người điều khiển đã có chuyến khác cùng giờ (`AIRCRAFT_BUSY`, `PILOT_BUSY`) | Chuyến kia đã xếp, ở khối khác hoặc bay khu vực | Chọn giờ khác, hoặc đổi phương tiện, người điều khiển |
| Khối chưa mở (`BLOCK_CLOSED`) | Khối chưa được mở cho đặt lịch | Chọn khối đang mở |
| Hồ sơ chưa đủ (`INELIGIBLE`) | Một mã chặn ở Mục 3.4 | Bổ sung, bấm "Kiểm lại hồ sơ" |
| Không qua xác nhận cuối T − 3 (`FINAL_CHECK_FAILED`) | Thiếu bảo hiểm hoặc hồ sơ hết hạn | Bổ sung, đặt lại |
| Đã qua khung (`SLOT_PASSED`) | Không còn kỳ xếp lịch nào trước ngày bay (đặt sau giờ chốt, Mục 3.4) | Đặt ngày khác, hoặc nhờ Trưởng bộ phận chạy kỳ xếp lịch bằng tay |
| Trưởng bộ phận từ chối (`REJECTED`) | Yêu cầu bị từ chối, lý do ở "Lịch sử chặn" | Sửa theo lý do, nộp yêu cầu mới |
| Trạm RIS mất (`STATION_DOWN`) | Khối bị khoá do trạm giáp khối mất (Mục 7) | Chờ kỳ sau |
| Chế độ nhiệm vụ (`MISSION_MODE`) | Vùng, khung giờ thuộc nhiệm vụ an ninh – quốc phòng | Đặt lại (có quyền ưu tiên) |

![Thao tác qua API: khách khác đặt cùng khung, Trưởng bộ phận chạy kỳ xếp lịch](img/api-xep-lich.jpg)

![Kết quả trên Cổng: xếp được một phần](img/portal-xep-mot-phan.jpg)

**Hồ sơ hỏng sau khi đã xếp.** CT không đạt, giấy tờ bị từ chối hoặc hết hạn, khách bị tạm ngừng, đổi cấu hình: B1 kiểm lại ngay khi
hồ sơ đổi và ở mỗi kỳ xếp lịch, kể cả sau mốc T − 3. Lịch vẫn giữ, khách nhận thông báo, và Trưởng bộ phận thấy chuyến trong bảng
**Chuyến đã xếp nhưng hồ sơ không còn đủ** ở đầu thẻ "Việc cần làm" (`/ops/registry`). Chưa bổ sung đủ thì chuyến không được cho
phép cất cánh (Mục 4.3); muốn trả khung thì bấm **Từ chối…**. Hồ sơ đủ lại thì khách nhận thêm thông báo "đã đủ trở lại". Khách bị
tạm ngừng chỉ nhận một thông báo kèm lý do, không nhận riêng cho từng chuyến.

**Xác nhận lần cuối T − 3 ngày làm việc:** B1 kiểm lại hồ sơ kèm bảo hiểm; thiếu thì huỷ khung, huỷ chuyến, ghi lý do và báo
khách. **Thông báo** hiện ở trang Tổng quan của Cổng: đã nhận yêu cầu, hồ sơ chưa đủ, đã xếp hay không, huỷ ở lần xác nhận cuối,
nhắc lịch T − 7, T − 3, T − 1. Thông báo gộp theo yêu cầu, dòng mới nhất ở trên. Bấm vào thông báo để đánh dấu đã đọc, hoặc bấm **Đánh
dấu đã đọc hết**.

**Khung trống lại.** Khi một khung đã xếp bị bỏ hoặc huỷ, khách từng không xếp được khung đó nhận thông báo để đặt lại. B1 không tự
xếp lại cho họ.

### 3.6 Bay khu vực ngoài hành lang (Khách hàng, Trưởng bộ phận)

Dành cho phương tiện **không bị giới hạn trong hành lang** (ví dụ phun rải trên cánh đồng). Khách tự khai **vùng** và **giờ bay**;
B1 kiểm, xếp lịch trong cùng kỳ 16:00, rồi quản lý chuyến như chuyến hành lang: hiệp đồng, kích hoạt, rào địa lý theo ranh vùng
khai, cho phép cất cánh, giám sát, thang dừng, hồ sơ chuyến. Khác hành lang: không có tim tuyến (không xét lệch tuyến), không theo 4
khung 2 giờ, không khoá xếp lịch khi mất trạm RIS (dựa vào Network Remote ID và telemetry qua mạng di động). Số chính thức có dạng
`KV-YYYYMMDD-NNNN`.

**Khách hàng, Cổng mục "Bay khu vực"** (`/portal/#/area`):

1. Chọn phương tiện, người điều khiển, nhóm ưu tiên, hình thức bay như Mục 3.4.
2. Vẽ vùng trên ảnh vệ tinh: bấm từng đỉnh, hoặc đặt tâm và bán kính. Bảng bên cạnh hiện toạ độ từng đỉnh; nút **Vị trí của tôi**
   lấy toạ độ hiện tại của máy. Vùng được phép trên giấy phép bay hiện viền xanh lá.
3. Nhập tên vùng, sàn, trần (mét so với mặt đất) và 1–10 khung giờ tự khai (mỗi khung 15 phút đến 4 giờ, trong 06:00–18:00, giá
   trị đề xuất).
4. Bấm **Kiểm tra**: B1 báo lỗi chặn (vùng quá lớn, tự cắt, chạm rào địa lý cứng, ngoài phạm vi giấy phép…), cảnh báo, và các
   chuyến đã xếp trùng giờ không tách biệt để chọn vùng hoặc giờ khác. Bấm **Nộp**.
5. Khi chưa có khung nào được xếp, **Điều chỉnh** vùng, trần, giờ được mà giữ số thứ tự. Theo dõi, kiểm lại hồ sơ, huỷ như yêu cầu
   hành lang ở **Yêu cầu của tôi**.

**Giấy phép bay ghi phạm vi.** Mỗi khung bay khu vực phải nằm trọn trong phạm vi (vùng, trần, sàn, giờ) của một giấy phép bay hoặc
giấy phép thử nghiệm đã xác nhận. Khách ghi phạm vi khi nộp giấy phép; Trưởng bộ phận ghi hoặc sửa theo bản giấy phép khi xác nhận
(Mục 3.3, bước 2). Chưa có giấy phép ghi phạm vi thì yêu cầu nhận số tạm với lý do `PERMIT_SCOPE`; khai vượt phạm vi đã ghi thì bị
từ chối ngay.

**Vùng chạm khối hành lang tính vào mức mỗi tuần.** Vùng chạm một khối thì mọi khung hành lang trùng giờ bay được tính là khung khách
giữ trên khối đó, gộp với bay hành lang (Mục 3.4). Ví dụ bay 06:00–10:00 chiếm 2 khung. Vượt mức thì B1 từ chối khi kiểm tra và khi nộp;
vùng không chạm khối nào thì không tính.

**Cán bộ, trang `/ops/area`:** khối hành lang, vùng khu vực đã xếp 7 ngày tới (đậm khi đang kích hoạt), chuyến khu vực đang bay
với toạ độ cập nhật mỗi giây. Kích hoạt vùng làm ở `/ops/` như một khối (Mục 4.1); chuyến khu vực cũng hiện trên bản đồ trực tiếp.
Chi tiết kỹ thuật: `docs/area-operations.md`.

![Cổng: khai vùng bay khu vực trên ảnh vệ tinh](img/kv-cong-khach.jpg)

![Trang vận hành Bay khu vực](img/kv-van-hanh.jpg)

## 4. Trước chuyến bay (2): vùng trời và cho phép cất cánh · Video 2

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
5. **Đóng khối** khi đã hạ cánh hết (Mục 8.2). Huỷ, đóng đều phải bấm lần thứ hai trong 4 giây để xác nhận.

![Trang vận hành Vùng trời](img/ops-vung-troi.jpg)

![Gói dữ liệu kích hoạt](img/ops-goi-du-lieu.jpg)

![Khối 1 đã kích hoạt](img/ops-kich-hoat.jpg)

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

Gọi `POST /v1/flights/{id}/takeoff-clearance` (Phụ lục A) với **danh mục 5 mục**, mỗi mục "đạt" kèm ghi chú, và xác nhận:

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

![Cho phép cất cánh bị từ chối: thiếu một mục kiểm tra](img/api-cho-phep-409.jpg)

![Chuyến vừa cất cánh trên bản đồ trực tiếp](img/live-cat-canh.jpg)

## 5. Trong chuyến bay: theo dõi · Video 3

### 5.1 Bản đồ trực tiếp `/ops/live`

Màn hình bố trí theo cách màn hình kiểm soát không lưu (ATC), gồm 5 **khung** (widget): Bản đồ trực tiếp; Cảnh báo đang mở;
Chuyến đang bay; Trạm RIS; Thang dừng, lệnh, nhiệm vụ, sự cố.

**Bố trí khung.** Kéo tiêu đề khung (dấu ⠿) để di chuyển, kéo góc dưới phải để đổi kích thước; khung bị đè tự dồn xuống. Nút ⧉ trên
tiêu đề **tách khung ra cửa sổ trình duyệt riêng** để kéo sang màn hình khác (phòng trực nhiều màn hình); chỗ cũ hiện "Khung này
đang mở ở cửa sổ riêng" với nút **Mở lại cửa sổ** và **Đưa về đây**. Bố cục, các khung đã tách, nền tối, âm thanh lưu trên máy
này; **Khôi phục bố cục mặc định** để về như ban đầu. Nút **Nền tối** / **Nền sáng** ở thanh trên cho phòng trực.

**Bản đồ.** Vẽ từ hình học khối, không cần nền bản đồ ngoài (chạy được trong mạng vận hành kín).
- Ký hiệu chuyến: xanh tuân thủ; đỏ không tuân thủ hoặc có cảnh báo nguy cấp. **Nhãn mục tiêu 3 dòng**: mã chuyến; độ cao so với mặt
  đất, mũi tên leo/hạ, tốc độ; Km trên tuyến. Trỏ chuột hoặc nhấp chọn để mở nhãn đầy đủ (độ lệch, pin, đường truyền, trạm, UAS ID).
  Nhãn tự tránh chồng nhau.
- **Vệt 20 giây** phía sau và **vector dự báo** phía trước (chọn 30, 60 hoặc 120 giây ở ô "Vector").
- Trạng thái vết: sống; **ngoại suy** khi mất mẫu quá 2 giây (ký hiệu X, vòng bất định lớn dần); **mất vết** quá 15 giây (ô đỏ ở
  vị trí cuối).
- Dải trong: **vùng bình thường ±500 m**; dải ngoài: **vùng dự phòng ±750 m** quanh tim tuyến (giá trị demo, chờ D6). Hình thoi:
  tàu bay có người lái (ADS-B) kèm vòng sai số; chấm cam: Remote ID lạ; ô vuông: trạm RIS.
- Phóng to bằng lăn chuột hoặc nút **+** / **−**, kéo để dịch, nhấp đúp hoặc **Toàn tuyến** để về toàn hành lang; ký hiệu và nhãn
  giữ cỡ trên màn hình.

**Cảnh báo đang mở**: nguy cấp lên đầu, nhóm theo chuyến. Báo động nguy cấp chưa xác nhận **nhấp nháy** trên bản đồ và trong danh
sách; bật **Âm thanh** để có tiếng báo riêng theo nhóm, lặp mỗi 4 giây tới khi xác nhận (chỉ kêu ở cửa sổ đang giữ khung cảnh báo).
Chọn một cảnh báo hoặc một dòng chuyến thì chuyến được tô sáng trên bản đồ.

**Chuyến đang bay**: km trên tuyến, độ lệch ngang, độ cao so với mặt đất, pin, đường truyền điều khiển, trạm phủ, tuổi mẫu; nút
**Dừng** (thang dừng cấp 1). **Thang dừng, lệnh, nhiệm vụ, sự cố**: Mục 6. **Trạm RIS**: mức suy giảm từng trạm và thời tiết đo
tại trạm (Mục 7). Dòng chữ nhỏ dưới bản đồ cho biết cảnh báo gần nhất hiện sau bao nhiêu mili giây tính từ giờ nguồn (yêu cầu ≤2
giây).

Ảnh và video ở Mục 5, 6 quay giao diện trước khi đổi sang kiểu ATC: nội dung, nút thao tác giống, chỉ khác cách bày.

Vị trí cập nhật 5 lần mỗi giây. Nguồn: telemetry của trạm điều khiển (I-07), Broadcast Remote ID và ADS-B thu tại trạm RIS (I-06),
Network Remote ID (F3411). Hệ thống **chỉ nhận biết giao thông hợp tác**.

![Bản đồ trực tiếp kiểu ATC: nhãn mục tiêu, vệt, vector dự báo, các khung kéo thả](img/live-atc.jpg)

![Khung "Cảnh báo đang mở" đã tách sang cửa sổ riêng](img/live-tach-cua-so.jpg)

![Nền tối cho phòng trực](img/live-nen-toi.jpg)

### 5.2 Xử lý cảnh báo

Với mỗi cảnh báo: đọc mô tả → liên lạc người điều khiển hoặc làm theo phương án → bấm **Xác nhận** (ghi nhận đã tiếp nhận, ai và
lúc nào) → khi xong bấm **Đóng**. Nhiều cảnh báo tự đóng khi điều kiện hết (tàu bay đi xa, phương tiện về tuyến, trạm hoạt động lại).
Mọi lần xác nhận, đóng ghi nhật ký kiểm toán.

| Cảnh báo | Mức | Khi nào | Cán bộ trực nên làm |
|---|---|---|---|
| Lệch tuyến | Cảnh báo / Nguy cấp | Lệch > 500 m (ngoài vùng bình thường) / > 750 m (vào vùng dự phòng, chuyến không tuân thủ) | Yêu cầu người điều khiển về tuyến; nguy cấp mà không về: thang dừng |
| Sắp chạm ranh | Cảnh báo | Còn < 200 m tới ranh khối đang kích hoạt | Yêu cầu đổi hướng ngay |
| Vượt ranh | Nguy cấp | Ra khỏi khối đang kích hoạt, hoặc khối chưa kích hoạt / đã đóng | B1 tự gửi lệnh hạ cánh; theo dõi lệnh, gọi người điều khiển, ký báo cáo sự cố |
| Vượt trần | Nguy cấp | Cao hơn trần khối hoặc trần bao | Yêu cầu hạ độ cao; không chấp hành: thang dừng |
| Đường truyền điều khiển | Cảnh báo / Nguy cấp | C2 suy giảm / mất (phương tiện báo) | Gọi người điều khiển; xác nhận phương tiện đang thực hiện quy trình mất liên lạc |
| Năng lượng | Cảnh báo / Nguy cấp | Pin dưới ngưỡng cảnh báo / nguy cấp | Yêu cầu quay về hoặc hạ cánh |
| Cờ an toàn | Theo cờ | Phương tiện bật cờ khẩn cấp | Gọi người điều khiển, chuẩn bị phương án khẩn nguy |
| Mất telemetry | Nguy cấp | Chuyến đang bay không gửi mẫu quá ngưỡng | Gọi người điều khiển; xem Remote ID tại trạm |
| Tàu bay có người lái | Nguy cấp | ADS-B cách < 2.000 m ngang và < 300 m đứng | Báo người điều khiển giữ khoảng cách, hạ độ cao hoặc giữ vị trí; báo cơ quan điều hành bay nếu cần |
| Remote ID lạ | Cảnh báo | Remote ID trong hành lang không thuộc chuyến nào | Báo lực lượng chức năng theo quy chế phối hợp |
| Remote ID lệch | Cảnh báo | Remote ID tại trạm lệch > 100 m so với telemetry | Kiểm thiết bị Remote ID, kiểm dữ liệu của khách |
| Lệnh chưa xác nhận / chưa thi hành / bị từ chối | Nguy cấp | Quá 5 s chưa xác nhận, quá 30 s chưa thấy thi hành, trạm từ chối | Gọi điện cho người điều khiển |
| Cất cánh khi đã dừng | Nguy cấp | Chuyến bị rút cho phép mà bật động cơ | Gọi người điều khiển, ra lệnh dừng |
| Chặng suy giảm, Trạm RIS, Trạm chưa áp cắt giảm | Cảnh báo | Suy giảm L1–L4 (Mục 7) | Theo Mục 7 |
| Hạn báo cáo sự cố / Hạn ký báo cáo bay thử | Cảnh báo / Nguy cấp | Sắp hoặc đã quá hạn ký | Ký báo cáo |
| `USS_CONFLICT` | Cảnh báo | Ý định bay giao với ý định của USS khác (Mục 4.2) | Phối hợp dời chuyến |

![Cảnh báo tàu bay có người lái](img/live-tau-bay-co-nguoi-lai.jpg)

![Cảnh báo lệch tuyến](img/live-lech-tuyen.jpg)

### 5.3 Tài khoản chỉ đọc

Cơ quan quản lý, Kiểm toán, Bộ phận điều phối bay tầm thấp mở được cùng các màn hình `/ops/` nhưng không có nút thao tác. Hệ thống
của tỉnh và cơ quan quản lý đọc dữ liệu qua **API chỉ đọc I-03** (`/oversight/v1/snapshot`, `/blocks`, `/flights`), không có dữ liệu
cá nhân. Network Remote ID (F3411) cho bên hiển thị được B1 cung cấp qua DSS.

![Màn hình chỉ đọc của cơ quan quản lý](img/live-chi-doc.jpg)

## 6. Xử lý xung đột và tình huống bất thường · Video 4

### 6.1 Rào địa lý: sắp chạm ranh, vượt ranh

Còn dưới 200 m tới ranh khối đang kích hoạt: cảnh báo **Sắp chạm ranh** (ranh chung giữa hai khối cùng của chuyến không tính).
Vượt ranh: cảnh báo nguy cấp **Vượt ranh** và **B1 tự gửi lệnh LAND** một lần (nguồn "rào địa lý"), trừ khi phương tiện đã tự
chuyển LAND/RTL hoặc đã ở dưới đất. Trên bản sao số, lệnh tới phương tiện trong 0,05–0,15 s; phương tiện 15 m/s vượt ranh khoảng
32 m. Cán bộ trực theo dõi lệnh trong bảng "Lệnh tới phương tiện" và ký báo cáo sự cố B1 tự lập.

![Vượt ranh: B1 tự ra lệnh hạ cánh](img/xl-vuot-ranh.jpg)

### 6.2 Lệnh tới phương tiện

B1 không điều khiển phương tiện trực tiếp: lệnh (HOLD dừng tại chỗ, RTL quay về điểm cất cánh, LAND hạ cánh tại chỗ) được B1
ký và gửi song song qua **kênh của trạm điều khiển của khách** (HTTPS, MQTT hoặc MAVLink) và **thiết bị Network Remote ID** (I-10,
giao thức tạm). Bảng **Lệnh tới phương tiện** cho thấy vòng đời: Đã lập → Đã gửi → Đã xác nhận → Đang thi hành → Đã xong; hoặc
Bị từ chối, Thất bại (quá 10 phút), Đã thay (có lệnh mới hơn), Đã huỷ. B1 chỉ coi là "đang thi hành" khi telemetry cho thấy phương
tiện thực sự đổi chế độ hoặc đang hạ. Quá 5 giây chưa xác nhận hoặc 30 giây chưa thi hành: có cảnh báo nguy cấp, **gọi điện
cho người điều khiển**.

### 6.3 Thang dừng 3 cấp

| Cấp | Phạm vi | Cách ra lệnh trên `/ops/live` |
|---|---|---|
| 1 – dừng thiết bị | Một chuyến | Nút **Dừng** trên dòng chuyến trong bảng "Chuyến đang bay" |
| 2 – dừng khối | Một khối (kể cả phương tiện đi lệch vào khối) | Chọn khối, bấm **Dừng khối** |
| 3 – dừng toàn hành lang | Mọi chuyến | **Dừng toàn hành lang** |

Bảng xác nhận hiện ngay trên trang: chọn hành động phương tiện phải làm (hạ cánh tại chỗ, quay về điểm cất cánh, dừng tại chỗ), ghi
lý do (ít nhất 3 ký tự), bấm **Ra lệnh dừng**. Chuyến đã cho phép mà chưa bay trong phạm vi bị **rút cho phép**; lệnh dừng cấp 2, 3
còn hiệu lực chặn mọi cho phép cất cánh mới trong phạm vi. Khách được báo.

**Gỡ dừng** (nút "Gỡ dừng…") bắt buộc **số văn bản xác nhận của Ban công tác liên ngành** và người, đơn vị xác nhận; thiếu thì trang
chặn. Chuyến bị rút cho phép trở về "đã xếp lịch" và phải được cho phép cất cánh lại.

![Thang dừng cấp 1: bảng xác nhận](img/xl-dung-cap1.jpg)

![Lệnh dừng khối đang hiệu lực](img/xl-dung-khoi.jpg)

### 6.4 Báo cáo sự cố

B1 **tự lập báo cáo nháp** khi có lệnh dừng, nhiệm vụ, vượt rào địa lý, lệnh quá hạn: dòng thời gian (lệnh, xác nhận, thi hành, cảnh
báo), vị trí, giới hạn đo, chuyến liên quan. **Hạn ký 10 phút** từ lúc xảy ra (đếm ngược trên trang; còn 2 phút có cảnh báo, quá
hạn thành nguy cấp). Cán bộ trực bấm **Ký…**, viết tường thuật (diễn biến, xử lý, hậu quả), đánh dấu xác nhận, **Ký và nộp**. Đã ký
thì không sửa được; cơ quan quản lý đọc được, khách không đọc được.

![Ký báo cáo sự cố](img/xl-bao-cao-su-co.jpg)

### 6.5 Nhiệm vụ an ninh – quốc phòng

Khi có văn bản yêu cầu, **Trưởng bộ phận** (đang trực, có MFA) bấm **Kích hoạt nhiệm vụ…**: số văn bản yêu cầu, cơ quan yêu cầu,
các khối (để trống là toàn hành lang), giờ kết thúc. B1 ngay lập tức:

1. huỷ mọi chuyến đã xếp, đã cho phép, bị rút cho phép trong vùng và khung giờ; yêu cầu bị huỷ được **quyền đặt lại** (xếp trước
   khi trùng khung) tới hết nhiệm vụ + 7 ngày; khách được báo;
2. ra lệnh dừng cấp 2 LAND cho từng khối (cấp 3 nếu toàn hành lang) cho mọi phương tiện đang bay trong vùng;
3. chặn kỳ xếp lịch xếp vào vùng, khung giờ nhiệm vụ.

Lệnh dừng của nhiệm vụ không gỡ riêng được. **Kết thúc nhiệm vụ…** cần văn bản xác nhận như gỡ dừng.

![Kích hoạt nhiệm vụ an ninh – quốc phòng](img/xl-nhiem-vu.jpg)

### 6.6 Tóm tắt: xung đột nào, xử lý ở đâu

| Xung đột | Phát hiện | Ai xử lý | Ở đâu |
|---|---|---|---|
| Hai yêu cầu tranh một khung | Kỳ xếp lịch 16:00 | Tự động theo thứ tự ưu tiên; khách chọn khung khác | Cổng khách hàng (Mục 3.5) |
| Trùng kế hoạch kích hoạt trên một khối | Khi lập kế hoạch | Trưởng bộ phận | `/ops/` (Mục 4.1) |
| Ý định bay giao với USS khác | Khi gửi ý định lên DSS | Trưởng bộ phận, Bộ phận điều phối bay tầm thấp | Cảnh báo `USS_CONFLICT` (Mục 4.2) |
| Tàu bay có người lái tới gần | ADS-B tại trạm RIS | Cán bộ trực | `/ops/live` (Mục 5.2) |
| Phương tiện lạ trong hành lang | Remote ID tại trạm | Cán bộ trực, lực lượng chức năng | `/ops/live` (Mục 5.2) |
| Lệch tuyến, vượt ranh, vượt trần | Giám sát tuân thủ | Cán bộ trực; B1 tự hạ cánh khi vượt ranh | `/ops/live` (Mục 6.1–6.3) |
| Nhiệm vụ an ninh – quốc phòng | Văn bản yêu cầu | Trưởng bộ phận | `/ops/live` (Mục 6.5) |

## 7. Suy giảm hệ thống · Video 5

| Mức trạm | Nghĩa | B1 làm gì | Cán bộ trực làm gì |
|---|---|---|---|
| L0 | Bình thường: cáp quang, điện lưới | Video 4K | — |
| L1 | Đường truyền 4G/5G | Gửi chính sách cắt giảm: video 1080p ≤2 Mbit/s, giữ dữ liệu an toàn 150 kbit/s | Theo dõi; không cần dừng |
| L2 | Mất trạm (không gửi trạng thái quá 5 s) | **Khoá xếp lịch chuyến mới** ở các khối giáp trạm (dải đỏ "Khoá xếp lịch chuyến mới"); cảnh báo **Chặng suy giảm** cho chuyến đang bay trong các khối đó | Cân nhắc cho hạ cánh nếu không còn giám sát chặng; báo kỹ sư vô tuyến và mạng |
| L3 | Máy chủ trung tâm hỏng | Trạm tự lưu dữ liệu (72 giờ), có màn hình tối thiểu tại trạm (chỉ xem); khi trung tâm chạy lại, trạm gửi bù giữ nhãn thời gian gốc | Theo phương án vận hành khi mất trung tâm |
| L4 | Trạm chạy lưu điện | Tắt video, camera, giám sát phổ; cảnh báo **Chặng suy giảm** nếu thời gian lưu điện còn lại ít hơn thời gian bay còn lại của chuyến trong chặng | Cân nhắc rút ngắn chuyến |

Dữ liệu an toàn (ADS-B, Remote ID, telemetry) **không bao giờ bị cắt**. Trạm chưa áp chính sách sau 30 giây: cảnh báo "Trạm chưa
áp cắt giảm". Trạm hoạt động lại: B1 tự gỡ khoá và đóng cảnh báo.

![L1: RIS-3 chuyển 4G/5G](img/sg-l1.jpg)

![L2: mất RIS-2, khoá xếp lịch khối giáp trạm](img/sg-l2.jpg)

**Lỗi của chính hệ thống** (máy chủ chậm, hỏng, CSDL, sao lưu, độ trễ) do Prometheus, Alertmanager và Grafana theo dõi và báo cho
kỹ sư CNTT (`docs/ops-monitoring.md`); màn hình vận hành chỉ hiện cảnh báo an toàn bay. Sao lưu và khôi phục:
`docs/backup-restore.md`.

## 8. Sau chuyến bay · Video 6

### 8.1 Hạ cánh

Phương tiện tắt động cơ liên tục 10 giây: B1 chuyển chuyến sang **đã hạ cánh**, chuyến rời bảng đang bay, ý định bay trên DSS kết
thúc (khi bật USS).

![Chuyến đã hạ cánh, rời bảng đang bay](img/kt-ha-canh.jpg)

### 8.2 Đóng khối

Trưởng bộ phận vào `/ops/`, bấm **Đóng khối** trên đợt kích hoạt rồi bấm lần nữa trong 4 giây. B1 từ chối đóng khi còn chuyến đã
cho phép hoặc đang bay trong khối. Khối về màu xám, kế hoạch sang "Đã xong".

![Khối 1 đã đóng](img/kt-dong-khoi.jpg)

### 8.3 Gói hồ sơ chuyến bay

Sau hạ cánh (chờ mẫu gửi bù, mặc định 60 giây), B1 tự lập **gói hồ sơ** ZIP niêm phong SHA-256 và ký: telemetry (CSV, Parquet),
quỹ đạo (GeoJSON, KML), cảnh báo, lệnh, lệnh dừng, sự cố, Remote ID và thời tiết tại trạm, nhật ký kiểm toán, trang tóm tắt PDF.
Gói không sửa được; lập lại thì thành phiên bản mới.

### 8.4 Báo cáo kết quả bay thử (`/ops/reports`)

B1 lập **nháp** ngay khi có gói, gồm 11 nhóm: thông tin chung; mục tiêu và phạm vi; vùng trời và cho phép cất cánh; diễn biến (cất,
hạ cánh, thời gian, quãng đường, cao nhất, tốc độ); bám tuyến; đường truyền điều khiển; năng lượng, cờ an toàn; chất lượng dữ liệu;
nhận dạng và giám sát; sự kiện, cảnh báo, lệnh, sự cố; giới hạn phép đo và kết luận.

1. Bấm **Xem** trên báo cáo nháp.
2. Kỹ thuật viên bay thử hoặc Trưởng bộ phận viết **mục tiêu**, **kết luận**, ghi chú từng nhóm; bấm **Lưu nháp**. Số liệu do B1
   tính từ gói, không sửa được.
3. Trưởng bộ phận đánh dấu "Tôi đã đọc toàn bộ báo cáo và phần giới hạn phép đo", bấm **Ký báo cáo**. B1 lưu PDF, chữ ký và mã băm;
   đã ký thì không sửa được, đính chính bằng phiên bản mới.
4. Tải **PDF đã ký**; liên kết **Phát lại đúng gói này**.

Hạn ký: 3 ngày làm việc từ lúc hạ cánh (năm đầu), còn dưới 1 ngày có cảnh báo.

![Báo cáo kết quả bay thử: viết mục tiêu, kết luận](img/kt-bao-cao.jpg)

![Báo cáo đã ký](img/kt-da-ky.jpg)

### 8.5 Phát lại (`/ops/replay`)

Chọn chuyến, bấm **Phát lại**: B1 mở gói (kiểm mã băm), dựng dữ liệu 10 Hz. Điều khiển: phát / dừng, tốc độ 0,1× đến 10×, kéo thanh
thời gian, nhảy tới từng sự kiện (cảnh báo, mốc lệnh, lệnh dừng, sự cố). Khoảng không có dữ liệu quá 2 giây được tô xám, ghi
"khoảng trống".

![Phát lại chuyến bay](img/kt-phat-lai.jpg)

### 8.6 Báo cáo tháng, báo cáo đột xuất

Ngày đầu tháng B1 tự lập nháp **báo cáo tháng** `BCT-YYYY-MM` (8 nhóm số liệu: chuyến, yêu cầu và lần chặn, kích hoạt khối, cảnh báo,
lệnh dừng và nhiệm vụ, sự cố, báo cáo bay thử, nhật ký truy vết). **Báo cáo đột xuất** cho kỳ tuỳ chọn, ghi ai yêu cầu và vì sao.
Viết, ký qua API `/v1/period-reports` (Phụ lục A); tài khoản chỉ đọc tải được PDF.

## 9. Câu hỏi thường gặp

**Khách gửi yêu cầu nhưng chỉ nhận số tạm?** Hồ sơ còn thiếu (xem "Lịch sử chặn"). Bổ sung trước hạn ghi trên yêu cầu; đủ
là B1 tự đổi sang số chính thức, thời điểm đến được giữ nguyên.

**Có yêu cầu mới, Trưởng bộ phận duyệt ở đâu?** Mở `/ops/registry`, thẻ "Việc cần làm": xác nhận giấy tờ, thiết bị còn thiếu; hồ
sơ đủ thì bấm **Duyệt…** để xếp lịch ngay, hoặc **Từ chối…** kèm lý do. Không duyệt thì kỳ xếp lịch 16:00 tự xếp (Mục 3.3).

**Đặt khung ngày mai nhưng không được xếp, lý do "Đã qua khung"?** Đặt sau 16:00 hoặc vào thứ Bảy, Chủ nhật: không còn kỳ xếp lịch nào
trước ngày bay (Mục 3.4).

**Cho phép cất cánh bị 409?** Đọc danh sách `failed` trong phản hồi: thường gặp là khối chưa kích hoạt phủ khung giờ, Trưởng bộ phận
chưa có ca trực, người ký chưa đăng nhập lại trong 10 phút, một mục danh mục chưa đạt, hoặc còn xung đột USS.

**Không đóng được khối?** Còn chuyến đã cho phép hoặc đang bay trong khối. Kiểm bảng "Chuyến đang bay" và trạng thái chuyến.

**Đã gỡ dừng mà phương tiện vẫn đứng yên?** Gỡ dừng không ra lệnh bay tiếp; người điều khiển quyết định. Chuyến bị rút cho phép phải
được cho phép cất cánh lại.

**Đăng nhập cùng lúc nhiều vai (khách, Trưởng bộ phận, Kỹ thuật viên) trên một máy để thử hoặc đào tạo?** Mọi tab trong một hồ sơ
trình duyệt dùng chung phiên đăng nhập, nên tab mới tự vào bằng người dùng cũ. Mở mỗi vai trong một nơi riêng: mỗi vai một hồ sơ Chrome
hoặc Edge (bấm ảnh đại diện, **Thêm**), hoặc mỗi vai một ngăn của Firefox Multi-Account Containers, hoặc mỗi vai một trình duyệt khác
nhau. Cửa sổ ẩn danh chỉ thêm được một vai, vì mọi cửa sổ ẩn danh dùng chung một phiên.

**Màn hình báo "chỉ xem, không thao tác được"?** Tài khoản chưa xác thực đa yếu tố, hoặc vai trò chỉ đọc.

**Thời gian trên màn hình theo múi giờ nào?** Giờ Việt Nam (UTC+7). API trả giờ UTC (ISO 8601).

## Phụ lục A. Lệnh mẫu cho thao tác qua API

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

## Phụ lục B. Thuật ngữ

| Thuật ngữ | Nghĩa |
|---|---|
| Khối | Một đoạn của hành lang (Khối 1–4), đơn vị kích hoạt vùng trời và xếp lịch |
| Khung | Một khoảng 2 giờ trong ngày để xếp lịch (4 khung mỗi ngày) |
| Kích hoạt | Đưa khối vào trạng thái được bay sau khi hiệp đồng với cơ quan điều hành bay |
| Vùng bình thường, vùng dự phòng | Dải ±500 m và ±750 m quanh tim tuyến (giá trị demo, D6) |
| Rào địa lý | Ranh khối đang kích hoạt và ranh cứng; vượt thì B1 tự ra lệnh hạ cánh |
| RIS | Trạm hạ tầng giám sát dọc hành lang (5 trạm): ADS-B, Remote ID, thời tiết, camera, giám sát phổ |
| C2 | Đường truyền điều khiển và chỉ huy giữa trạm điều khiển và phương tiện |
| CT-1…CT-8 | Các bài thử tuân thủ của phương tiện tại khu thử, hiệu lực 12 tháng |
| USS, DSS | Nhà cung cấp dịch vụ UTM; dịch vụ khám phá và đồng bộ dữ liệu giữa các USS (InterUSS) |
| Ý định bay | Vùng 4 chiều một chuyến dự định dùng, công bố qua DSS (ASTM F3548) |
| Network Remote ID | Nhận dạng từ xa qua mạng (ASTM F3411) |
| Gói hồ sơ | Tệp ZIP niêm phong mọi dữ liệu của một chuyến, dùng để phát lại và giải trình |

## Phụ lục C. Giới hạn của bản hiện tại

- Tầng độ cao 20–150 m so với mặt đất (D3), ngưỡng vùng 500/750 m (D6), độ cao địa hình và geoid dùng cho DSS là **giá trị tạm**.
- Hình học khối theo KML hành lang v2.6 **dự thảo**, chưa phải vùng trời đã phê duyệt.
- I-02 (tra đăng ký), I-05 (hiệp đồng điện tử), I-09, Phụ lục 05, 07 chưa có giao thức chính thức: B1 dùng bản giả lập hoặc giao thức tạm.
- Chạy xếp lịch tay, lịch trực, cho phép cất cánh chưa có màn hình; tải tệp giấy tờ chưa có (ô "Tệp" chỉ là tham chiếu).
- Video quay trước khi có màn hình Hồ sơ, đăng ký tài khoản, bay khu vực và bản đồ trực tiếp kiểu ATC; tài liệu này mô tả giao
  diện hiện tại.
- Thông báo cho khách hiện chỉ trên Cổng; thư điện tử, tin nhắn làm sau.

## Phụ lục D. Quay lại video

Video được quay tự động bằng `tools/tutorial/` trên bản sao số, nên quay lại được sau mỗi lần đổi giao diện:

```bash
# B1 trên CSDL mới, báo cáo lập nhanh
B1_DATABASE_URL=… B1_JWKS_FILE=.dev/jwks.json B1_OIDC_ISSUER=https://idp.b1.local/realms/b1 B1_RECORDS_SETTLE_S=5 \
  uvicorn --factory b1.app:create_app --port 8011
python tools/tutorial/world.py --base http://localhost:8011 &       # thế giới mô phỏng, máy chủ kịch bản :9100
curl localhost:9100/setup                                            # tài khoản, trạm RIS ảo, khối 2–4
node tools/tutorial/record.js http://localhost:8011 out/             # 6 tệp .webm + phụ đề (khoảng 20 phút)
python tools/tutorial/encode.py out/ docs/huong-dan-su-dung/video/   # .mp4 H.264, tua nhanh đoạn chờ, phụ đề .srt khớp
python tools/tutorial/frames.py out/ docs/huong-dan-su-dung/img      # ảnh minh hoạ cho tài liệu này
sh tools/tutorial/build_pdf.sh Huong-dan-su-dung-B1.pdf              # bản PDF (cần pandoc)
python tools/tutorial/build_wiki.py                                 # tách tài liệu này thành các trang docs/wiki/
```
