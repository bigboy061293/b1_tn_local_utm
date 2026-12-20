<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# 3. Trước chuyến bay (1): hồ sơ và đặt lịch

← [2. Vai trò và quyền](02-Vai-tro-va-quyen.md) · [Mục lục](Home.md#mục-lục) · [4. Trước chuyến bay (2): vùng trời và cho phép cất cánh](04-Vung-troi-va-cho-phep-cat-canh.md) →

> ▶ **Video 1:** [01-dang-ky-va-dat-lich.mp4](../huong-dan-su-dung/video/01-dang-ky-va-dat-lich.mp4) · phụ đề [01-dang-ky-va-dat-lich.srt](../huong-dan-su-dung/video/01-dang-ky-va-dat-lich.srt)

### 3.1 Lập hồ sơ khách hàng (Trưởng bộ phận)

Kỹ sư CNTT cấp tài khoản người dùng gắn với tổ chức của khách. Trưởng bộ phận lập hồ sơ khách hàng và đặt hạng
(`POST /v1/registry/customers`, [Phụ lục A](Phu-luc-A-Lenh-mau-API.md)). Khách chưa có hồ sơ thì Cổng báo "Tài khoản cần được bộ phận quản lý hành lang cấp và
gắn với khách hàng". Hồ sơ gửi từ cổng đăng ký bay của tỉnh (I-01) với khách chưa có trong B1 bị từ chối `CUSTOMER_UNKNOWN`,
không tự tạo.

![Cổng khách hàng: trang tổng quan](../huong-dan-su-dung/img/portal-tong-quan.jpg)

### 3.2 Khai phương tiện bay và người điều khiển (Khách hàng)

1. Vào **Phương tiện bay**, điền biểu mẫu "Thêm phương tiện": UAS ID (số sê-ri ANSI/CTA-2063-A), số đăng ký Việt Nam, mẫu,
   khối lượng cất cánh tối đa (kg), tốc độ lớn nhất (m/s), mã thiết bị quản lý hoạt động bay, phiên bản phần mềm bay tự động
   và cấu hình vô tuyến; đánh dấu "Đang thử nghiệm" nếu đúng. Bấm **Thêm**.
2. Nút **Tra I-02** đối chiếu số đăng ký với cơ sở dữ liệu của Bộ Công an (khi có kết nối). Khớp sê-ri, còn hiệu lực thì giấy
   chứng nhận đăng ký được xác nhận tự động.
3. Vào **Người điều khiển**, nhập họ tên và mã định danh thống nhất, bấm **Thêm**.

> **Chú ý:** đổi phiên bản phần mềm bay tự động hoặc cấu hình vô tuyến sau khi đã thử CT-1…8 làm mọi kết quả thử cũ mất hiệu
> lực; phải thử lại trước khi đặt lịch.

![Thêm phương tiện bay](../huong-dan-su-dung/img/portal-phuong-tien.jpg)

### 3.3 Nộp giấy tờ (Khách hàng) và xác nhận (Trưởng bộ phận)

Vào **Giấy tờ**, chọn loại, chọn giấy tờ của ai (khách hàng, phương tiện hay người điều khiển), nhập số và thời hạn hiệu lực, bấm
**Nộp**. Giấy tờ ở trạng thái "Đã nộp, chờ xác nhận" tới khi Trưởng bộ phận xác nhận.

| Loại giấy tờ | Của | Cần khi |
|---|---|---|
| Giấy chứng nhận đăng ký hoặc đăng ký tạm thời | Phương tiện | Luôn luôn |
| Giấy xác nhận tình trạng kỹ thuật | Phương tiện | Phương tiện đang thử nghiệm |
| Giấy phép người điều khiển | Người điều khiển | Bay ngoài tầm nhìn hoặc phương tiện từ 2 kg |
| Giấy phép thử nghiệm hoặc phép bay | Khách hàng | Luôn luôn, phải có ngay khi đặt lịch |
| Bảo hiểm | Khách hàng | Kiểm ở lần xác nhận cuối T − 3 ngày làm việc |

Trưởng bộ phận xác nhận hoặc từ chối từng giấy tờ, xác nhận thiết bị quản lý hoạt động bay; Kỹ thuật viên bay thử ghi kết quả
CT-1…CT-8 (hiệu lực 12 tháng, gắn với cấu hình lúc thử). Ba việc này làm qua API ([Phụ lục A](Phu-luc-A-Lenh-mau-API.md)).

![Năm giấy tờ đã nộp, chờ xác nhận](../huong-dan-su-dung/img/portal-giay-to.jpg)

![Thao tác qua API: Trưởng bộ phận xác nhận hồ sơ, Kỹ thuật viên ghi CT-1…8](../huong-dan-su-dung/img/api-xac-nhan-ho-so.jpg)

### 3.4 Đặt lịch bay (Khách hàng)

1. Vào **Đặt lịch bay**. Chọn phương tiện, người điều khiển, nhóm ưu tiên (1–4, theo Phụ lục 05), hình thức bay (trong hay ngoài
   tầm nhìn), các khối (khối chưa mở bị khoá; 6 tháng đầu chỉ Khối 1).
2. Chọn ngày bắt đầu (từ ngày mai đến 60 ngày tới) và số ngày (tối đa 5 ngày liên tục).
3. Trong bảng khung bay, mỗi ngày có 4 khung 2 giờ (06:00, 08:30, 13:30, 16:00, giá trị đề xuất). Bấm ô **Còn trống** để chọn;
   ô **Đã kín** là khối đã xếp cho người khác; dòng nhỏ "n đang chờ" cho biết số yêu cầu khác đang chờ khung đó.
4. Cổng **xem trước điều kiện hồ sơ** cho các ngày đã chọn:
   - đủ: "Hồ sơ đủ điều kiện… Yêu cầu sẽ nhận số thứ tự chính thức";
   - thiếu: liệt kê từng mục thiếu. Vẫn gửi được; yêu cầu nhận **số tạm** `TAM-…` và được giữ chỗ 3 ngày làm việc để bổ sung.
5. Bấm **Gửi yêu cầu**. B1 ghi thời điểm đến tới từng giây; số chính thức có dạng `HL-YYYYMMDD-NNNN`.

![Đặt lịch: bảng khung bay và xem trước điều kiện hồ sơ](../huong-dan-su-dung/img/portal-dat-lich.jpg)

**Theo dõi yêu cầu.** Mục **Yêu cầu của tôi** liệt kê số thứ tự, khối, trạng thái. Bấm một dòng để xem chi tiết: vị trí trong
hàng chờ, trạng thái từng khung, lý do không xếp được, và **Lịch sử chặn** (từng quy tắc chưa đạt, ở giai đoạn nào).
Khi đã bổ sung hồ sơ, bấm **Kiểm lại hồ sơ**: đủ thì số tạm đổi thành số chính thức và **giữ nguyên thời điểm đến**. Quá hạn giữ
chỗ thì yêu cầu hết hiệu lực. Nút **Huỷ yêu cầu** huỷ các khung chưa bay.

![Chi tiết yêu cầu có số tạm và lịch sử chặn](../huong-dan-su-dung/img/portal-lich-su-chan.jpg)

| Mã chặn | Nghĩa |
|---|---|
| `OWNERSHIP` | Phương tiện, người điều khiển không thuộc khách hàng đang hoạt động |
| `REGISTRATION` | Thiếu giấy chứng nhận đăng ký hoặc đăng ký tạm thời còn hiệu lực |
| `TECHNICAL_STATUS` | Phương tiện đang thử nghiệm thiếu giấy xác nhận tình trạng kỹ thuật |
| `PILOT_LICENCE` | Người điều khiển thiếu giấy phép |
| `FLIGHT_MGMT_DEVICE` | Thiếu thiết bị quản lý hoạt động bay đã xác nhận |
| `PERMIT` | Thiếu giấy phép thử nghiệm hoặc phép bay (chặn ngay khi nộp) |
| `CONFORMANCE` | Chưa đạt đủ CT-1…CT-8 còn hiệu lực với cấu hình hiện tại |
| `INSURANCE` | Thiếu bảo hiểm còn hiệu lực (kiểm ở T − 3) |

### 3.5 Kỳ xếp lịch và xung đột lịch

**Kỳ xếp lịch 16:00** các ngày làm việc (tự chạy; Trưởng bộ phận chạy tay được bằng `POST /v1/scheduling/runs`):

1. Kiểm lại mọi số tạm và yêu cầu đang chờ; thiếu thì chặn và ghi lý do.
2. Xếp theo thứ tự: **nhóm ưu tiên → quyền đặt lại còn hạn → hạng khách hàng A, B, C → thời điểm đến**.
3. Giới hạn: chỉ khối đang mở; **mỗi khối 1 chuyến mỗi khung; toàn hành lang tối đa 2 chuyến mỗi khung**.
4. Khung được xếp tạo chuyến bay ở trạng thái "đã xếp lịch", chờ cho phép cất cánh. Mọi quyết định và lý do được lưu kèm mã băm
   đầu vào để giải trình.

Khi hai yêu cầu tranh cùng khung, yêu cầu đứng sau theo thứ tự trên nhận "Không xếp được" với lý do; các khung khác của yêu cầu
vẫn được xếp nếu còn chỗ (trạng thái "Xếp được một phần"). B1 **không đẩy** lịch đã xếp: yêu cầu ưu tiên cao đến sau không lấy
lại khung đã xếp cho người khác; chỉ nhiệm vụ an ninh – quốc phòng mới huỷ hàng loạt ([Mục 6.5](06-Xu-ly-xung-dot-va-bat-thuong.md#65-nhiệm-vụ-an-ninh--quốc-phòng)).

| Lý do không xếp được | Nghĩa | Khách nên làm |
|---|---|---|
| Khối đã xếp cho yêu cầu ưu tiên hơn (`BLOCK_TAKEN`) | Yêu cầu khác đứng trước theo thứ tự xếp | Chọn khung, ngày khác |
| Hành lang đủ 2 chuyến (`CORRIDOR_FULL`) | Đã có 2 chuyến trong khung trên toàn hành lang | Chọn khung khác |
| Khối chưa mở (`BLOCK_CLOSED`) | Khối chưa được mở cho đặt lịch | Chọn khối đang mở |
| Hồ sơ chưa đủ (`INELIGIBLE`) | Một mã chặn ở [Mục 3.4](#34-đặt-lịch-bay-khách-hàng) | Bổ sung, bấm "Kiểm lại hồ sơ" |
| Không qua xác nhận cuối T − 3 (`FINAL_CHECK_FAILED`) | Thiếu bảo hiểm hoặc hồ sơ hết hạn | Bổ sung, đặt lại |
| Trạm RIS mất (`STATION_DOWN`) | Khối bị khoá do trạm giáp khối mất ([Mục 7](07-Suy-giam-he-thong.md)) | Chờ kỳ sau |
| Chế độ nhiệm vụ (`MISSION_MODE`) | Vùng, khung giờ thuộc nhiệm vụ an ninh – quốc phòng | Đặt lại (có quyền ưu tiên) |

![Thao tác qua API: khách khác đặt cùng khung, Trưởng bộ phận chạy kỳ xếp lịch](../huong-dan-su-dung/img/api-xep-lich.jpg)

![Kết quả trên Cổng: xếp được một phần](../huong-dan-su-dung/img/portal-xep-mot-phan.jpg)

**Xác nhận lần cuối T − 3 ngày làm việc:** B1 kiểm lại hồ sơ kèm bảo hiểm; thiếu thì huỷ khung, huỷ chuyến, ghi lý do và báo
khách. **Thông báo** hiện ở trang Tổng quan của Cổng: đã nhận yêu cầu, hồ sơ chưa đủ, đã xếp hay không, huỷ ở lần xác nhận cuối,
nhắc lịch T − 7, T − 3, T − 1. Bấm vào thông báo để đánh dấu đã đọc.

---

← [2. Vai trò và quyền](02-Vai-tro-va-quyen.md) · [Mục lục](Home.md#mục-lục) · [4. Trước chuyến bay (2): vùng trời và cho phép cất cánh](04-Vung-troi-va-cho-phep-cat-canh.md) →
