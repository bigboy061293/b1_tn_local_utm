<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# 3. Trước chuyến bay (1): hồ sơ và đặt lịch

← [2. Vai trò và quyền](02-Vai-tro-va-quyen.md) · [Mục lục](Home.md#mục-lục) · [4. Trước chuyến bay (2): vùng trời và cho phép cất cánh](04-Vung-troi-va-cho-phep-cat-canh.md) →

> ▶ **Video 1:** [01-dang-ky-va-dat-lich.mp4](../huong-dan-su-dung/video/01-dang-ky-va-dat-lich.mp4) · phụ đề [01-dang-ky-va-dat-lich.srt](../huong-dan-su-dung/video/01-dang-ky-va-dat-lich.srt)

### 3.1 Tài khoản và hồ sơ khách hàng (Người dùng mới, Kỹ sư CNTT, Trưởng bộ phận)

**Bước 1. Xin cấp tài khoản (người dùng mới).** Mọi người dùng, khách hàng hay cán bộ, có tài khoản ở bên cấp danh tính của tỉnh
trước. Mở trang chủ (`/`), chọn vai trò và đăng nhập lần đầu, B1 báo chưa có tài khoản và hiện nút **Gửi yêu cầu cấp
tài khoản**, dẫn tới `/portal/register`. Điền họ tên, đơn vị công tác, thư điện tử, điện thoại, chọn vai trò xin cấp và ghi công
việc cần làm trên B1, bấm **Gửi yêu cầu**. Trang hiện trạng thái yêu cầu (đang chờ duyệt, đã duyệt, bị từ chối kèm lý do); khi chờ,
người gửi rút yêu cầu được. Gửi yêu cầu không tự cho quyền gì.

![Xin cấp tài khoản B1](../huong-dan-su-dung/img/tk-dang-ky.jpg)

**Bước 2. Duyệt tài khoản (Kỹ sư CNTT, `/ops/accounts`, cần MFA).** Thẻ **Chờ duyệt** liệt kê yêu cầu kèm người đăng ký, đơn vị tự
khai, vai trò xin, lý do; dòng "đăng nhập không MFA" nếu người gửi chưa bật xác thực đa yếu tố. Bấm **Duyệt…**: bỏ bớt vai trò nếu
không cần, chọn đơn vị (hoặc **+ Thêm đơn vị mới…**), đặt ngày hết hạn (bắt buộc với khách hàng, gợi ý 90 ngày). Tài khoản khách
hàng phải gắn với đơn vị loại "Khách hàng". Bấm **Từ chối…** thì phải ghi lý do; người gửi đọc được. Thẻ **Đã xử lý** và **Tài
khoản** để rà soát.

![Kỹ sư CNTT duyệt yêu cầu cấp tài khoản](../huong-dan-su-dung/img/tk-duyet.jpg)

**Bước 3. Lập hồ sơ khách hàng (Trưởng bộ phận, `/ops/registry`, thẻ "Khách hàng").** Bấm **Lập hồ sơ khách hàng…**, chọn tổ
chức (chỉ hiện tổ chức khách hàng chưa có hồ sơ), sửa tên nếu cần, nhập mã định danh thống nhất (nếu có), chọn hạng A/B/C (dùng khi
trùng khung) và loại (nhà khai thác bay, bộ phận đào tạo). Trong hồ sơ khách hàng, Trưởng bộ phận đổi hạng (áp cho cả yêu cầu đang chờ) hoặc
**Tạm ngừng khách hàng**: phải ghi lý do, khách nhận thông báo và thấy lý do trên mọi trang của Cổng. Khách tạm ngừng vẫn xem được
hồ sơ nhưng không nộp được yêu cầu, giấy tờ mới; chuyến đã xếp giữ lịch nhưng không được cất cánh. Khách chưa có hồ sơ thì Cổng báo "Tài khoản cần được bộ phận quản lý hành
lang cấp và gắn với khách hàng". Hồ sơ gửi từ cổng đăng ký bay của tỉnh (I-01) với khách chưa có trong B1 bị từ chối
`CUSTOMER_UNKNOWN`, không tự tạo.

![Cổng khách hàng: trang tổng quan](../huong-dan-su-dung/img/portal-tong-quan.jpg)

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

![Thêm phương tiện bay](../huong-dan-su-dung/img/portal-phuong-tien.jpg)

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

![Năm giấy tờ đã nộp, chờ xác nhận](../huong-dan-su-dung/img/portal-giay-to.jpg)

**Trưởng bộ phận làm gì khi có yêu cầu bay mới.** Yêu cầu đủ hồ sơ nhận số chính thức; yêu cầu thiếu hồ sơ nhận số tạm `TAM-…`
và chờ bổ sung. Trên màn hình **Hồ sơ** (`/ops/registry`, cần MFA để thao tác), Trưởng bộ phận làm cho hồ sơ đủ, rồi **duyệt**
(xếp lịch ngay) hoặc **từ chối** yêu cầu. Yêu cầu không được duyệt tay vẫn được kỳ xếp lịch 16:00 tự xếp ([Mục 3.5](#35-kỳ-xếp-lịch-và-xung-đột-lịch)).

1. Thẻ **Việc cần làm**, bảng **Yêu cầu bay đang chờ**: mỗi yêu cầu số tạm hoặc đang chờ xếp, kèm khách hàng, phương tiện, khung
   bay, khối và cột **Hồ sơ còn thiếu** (yêu cầu xếp theo thứ tự ưu tiên của kỳ xếp lịch; cùng quy tắc kỳ xếp lịch dùng, mã ở bảng [Mục 3.4](#34-đặt-lịch-bay-khách-hàng)). Cột ghi "Đủ" thì duyệt được (bước 6).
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
   **phạm vi được phép bay** theo bản giấy phép (cần cho bay khu vực, [Mục 3.6](#36-bay-khu-vực-ngoài-hành-lang-khách-hàng-trưởng-bộ-phận)). Giấy hết hạn, hoặc số đăng ký đã xác nhận cho máy khác,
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

![Màn hình Hồ sơ: yêu cầu đang chờ và hồ sơ còn thiếu, giấy tờ và thiết bị chờ xác nhận](../huong-dan-su-dung/img/hs-viec-can-lam.jpg)

![Hồ sơ còn thiếu chia theo người phải làm; nút Duyệt mờ khi còn thiếu](../huong-dan-su-dung/img/hs-con-thieu.jpg)

![Duyệt yêu cầu: xếp lịch ngay](../huong-dan-su-dung/img/hs-duyet-yeu-cau.jpg)

![Xem và xác nhận một giấy tờ](../huong-dan-su-dung/img/hs-xac-nhan-giay-to.jpg)

![Hồ sơ một khách hàng](../huong-dan-su-dung/img/hs-khach-hang.jpg)

![Kỹ thuật viên bay thử ghi kết quả CT-1…8](../huong-dan-su-dung/img/hs-ct.jpg)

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

![Đặt lịch: bảng khung bay và xem trước điều kiện hồ sơ](../huong-dan-su-dung/img/portal-dat-lich.jpg)

![Đặt lịch vào Chủ nhật: Cổng báo giờ chốt, sớm nhất thứ Ba](../huong-dan-su-dung/img/portal-dat-lich-sau-gio-chot.jpg)

**Theo dõi yêu cầu.** Mục **Yêu cầu của tôi** liệt kê số thứ tự, khối, trạng thái. Bấm một dòng để xem chi tiết: trạng thái
và vị trí chờ của từng khung (chỉ đếm người tranh đúng khung đó), hồ sơ đang thiếu, lý do không xếp được, và **Lịch sử chặn** (từng quy tắc chưa đạt, ở giai đoạn nào).
Khi đã bổ sung hồ sơ, bấm **Kiểm lại hồ sơ**: đủ thì số tạm đổi thành số chính thức và **giữ nguyên thời điểm đến**; số tạm cũ vẫn
hiện bên dưới số mới. Quá hạn
bổ sung thì yêu cầu hết hiệu lực. Nút **Bỏ khung này** bỏ một khung và giữ các khung khác; nút **Huỷ yêu cầu** huỷ mọi khung chưa bay; chuyến đã được cho phép cất cánh hoặc đang bay thì liên
hệ cán bộ trực ban. Yêu cầu đang chờ mà hồ sơ hỏng thì khách được báo ngay.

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
| `INSURANCE` | Thiếu bảo hiểm còn hiệu lực (kiểm khi ngày bay còn từ 3 ngày làm việc trở xuống) |
| `PERMIT_SCOPE` | Bay khu vực: chưa có giấy phép đã xác nhận ghi phạm vi bao trọn vùng, trần, giờ ([Mục 3.6](#36-bay-khu-vực-ngoài-hành-lang-khách-hàng-trưởng-bộ-phận)) |

### 3.5 Kỳ xếp lịch và xung đột lịch

**Kỳ xếp lịch 16:00** thứ Hai đến thứ Sáu, kể cả ngày lễ (tự chạy; Trưởng bộ phận chạy tay được bằng `POST /v1/scheduling/runs`) xếp mọi yêu cầu
chưa được duyệt tay. Yêu cầu Trưởng bộ phận đã duyệt ([Mục 3.3](#33-nộp-giấy-tờ-khách-hàng-và-xác-nhận-trưởng-bộ-phận), bước 6) được xếp ngay lúc duyệt, kỳ 16:00 không xếp lại; khung đã
xếp bằng duyệt chiếm chỗ như mọi khung đã xếp khác.

1. Kiểm lại mọi số tạm và yêu cầu đang chờ; thiếu thì chặn và ghi lý do.
2. Xếp theo thứ tự: **nhóm ưu tiên → quyền đặt lại còn hạn → hạng khách hàng A, B, C → thời điểm đến**.
3. Giới hạn: chỉ khối đang mở; **mỗi khối 1 chuyến mỗi khung; toàn hành lang tối đa 2 chuyến mỗi khung**; một phương tiện hoặc
   một người điều khiển không có hai chuyến cùng giờ, kể cả một chuyến hành lang và một chuyến bay khu vực.
4. Khung được xếp tạo chuyến bay ở trạng thái "đã xếp lịch", chờ cho phép cất cánh. Mọi quyết định và lý do được lưu kèm mã băm
   đầu vào để giải trình.

Khi hai yêu cầu tranh cùng khung, yêu cầu đứng sau theo thứ tự trên nhận "Không xếp được" với lý do; các khung khác của yêu cầu
vẫn được xếp nếu còn chỗ (trạng thái "Xếp được một phần"). B1 **không đẩy** lịch đã xếp: yêu cầu ưu tiên cao đến sau không lấy
lại khung đã xếp cho người khác; chỉ nhiệm vụ an ninh – quốc phòng mới huỷ hàng loạt ([Mục 6.5](06-Xu-ly-xung-dot-va-bat-thuong.md#65-nhiệm-vụ-an-ninh--quốc-phòng)).

| Lý do không xếp được | Nghĩa | Khách nên làm |
|---|---|---|
| Khối đã xếp cho yêu cầu khác (`BLOCK_TAKEN`) | Yêu cầu khác đứng trước theo thứ tự xếp, hoặc được duyệt trước | Chọn khung, ngày khác |
| Đã đủ số khung tối đa trong tuần (`QUOTA`) | Khách đã giữ đủ mức mỗi tuần trên khối này | Chọn tuần khác, hoặc bỏ bớt yêu cầu khác |
| Hành lang đủ 2 chuyến (`CORRIDOR_FULL`) | Đã có 2 chuyến trong khung trên toàn hành lang | Chọn khung khác |
| Phương tiện, người điều khiển đã có chuyến khác cùng giờ (`AIRCRAFT_BUSY`, `PILOT_BUSY`) | Chuyến kia đã xếp, ở khối khác hoặc bay khu vực | Chọn giờ khác, hoặc đổi phương tiện, người điều khiển |
| Khối chưa mở (`BLOCK_CLOSED`) | Khối chưa được mở cho đặt lịch | Chọn khối đang mở |
| Hồ sơ chưa đủ (`INELIGIBLE`) | Một mã chặn ở [Mục 3.4](#34-đặt-lịch-bay-khách-hàng) | Bổ sung, bấm "Kiểm lại hồ sơ" |
| Không qua xác nhận cuối T − 3 (`FINAL_CHECK_FAILED`) | Thiếu bảo hiểm hoặc hồ sơ hết hạn | Bổ sung, đặt lại |
| Đã qua khung (`SLOT_PASSED`) | Không còn kỳ xếp lịch nào trước ngày bay (đặt sau giờ chốt, [Mục 3.4](#34-đặt-lịch-bay-khách-hàng)) | Đặt ngày khác, hoặc nhờ Trưởng bộ phận chạy kỳ xếp lịch bằng tay |
| Trưởng bộ phận từ chối (`REJECTED`) | Yêu cầu bị từ chối, lý do ở "Lịch sử chặn" | Sửa theo lý do, nộp yêu cầu mới |
| Trạm RIS mất (`STATION_DOWN`) | Khối bị khoá do trạm giáp khối mất ([Mục 7](07-Suy-giam-he-thong.md)) | Chờ kỳ sau |
| Chế độ nhiệm vụ (`MISSION_MODE`) | Vùng, khung giờ thuộc nhiệm vụ an ninh – quốc phòng | Đặt lại (có quyền ưu tiên) |

![Thao tác qua API: khách khác đặt cùng khung, Trưởng bộ phận chạy kỳ xếp lịch](../huong-dan-su-dung/img/api-xep-lich.jpg)

![Kết quả trên Cổng: xếp được một phần](../huong-dan-su-dung/img/portal-xep-mot-phan.jpg)

**Hồ sơ hỏng sau khi đã xếp.** CT không đạt, giấy tờ bị từ chối hoặc hết hạn, khách bị tạm ngừng, đổi cấu hình: B1 kiểm lại ngay khi
hồ sơ đổi và ở mỗi kỳ xếp lịch, kể cả sau mốc T − 3. Lịch vẫn giữ, khách nhận thông báo, và Trưởng bộ phận thấy chuyến trong bảng
**Chuyến đã xếp nhưng hồ sơ không còn đủ** ở đầu thẻ "Việc cần làm" (`/ops/registry`). Chưa bổ sung đủ thì chuyến không được cho
phép cất cánh ([Mục 4.3](04-Vung-troi-va-cho-phep-cat-canh.md#43-cho-phép-cất-cánh-cán-bộ-an-toàn-bay-trực-ban-hoặc-trưởng-bộ-phận)); muốn trả khung thì bấm **Từ chối…**. Hồ sơ đủ lại thì khách nhận thêm thông báo "đã đủ trở lại". Khách bị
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

1. Chọn phương tiện, người điều khiển, nhóm ưu tiên, hình thức bay như [Mục 3.4](#34-đặt-lịch-bay-khách-hàng).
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
([Mục 3.3](#33-nộp-giấy-tờ-khách-hàng-và-xác-nhận-trưởng-bộ-phận), bước 2). Chưa có giấy phép ghi phạm vi thì yêu cầu nhận số tạm với lý do `PERMIT_SCOPE`; khai vượt phạm vi đã ghi thì bị
từ chối ngay.

**Vùng chạm khối hành lang tính vào mức mỗi tuần.** Vùng chạm một khối thì mọi khung hành lang trùng giờ bay được tính là khung khách
giữ trên khối đó, gộp với bay hành lang ([Mục 3.4](#34-đặt-lịch-bay-khách-hàng)). Ví dụ bay 06:00–10:00 chiếm 2 khung. Vượt mức thì B1 từ chối khi kiểm tra và khi nộp;
vùng không chạm khối nào thì không tính.

**Cán bộ, trang `/ops/area`:** khối hành lang, vùng khu vực đã xếp 7 ngày tới (đậm khi đang kích hoạt), chuyến khu vực đang bay
với toạ độ cập nhật mỗi giây. Kích hoạt vùng làm ở `/ops/` như một khối ([Mục 4.1](04-Vung-troi-va-cho-phep-cat-canh.md#41-kích-hoạt-khối-vùng-trời-trưởng-bộ-phận-ops)); chuyến khu vực cũng hiện trên bản đồ trực tiếp.
Chi tiết kỹ thuật: `docs/area-operations.md`.

![Cổng: khai vùng bay khu vực trên ảnh vệ tinh](../huong-dan-su-dung/img/kv-cong-khach.jpg)

![Trang vận hành Bay khu vực](../huong-dan-su-dung/img/kv-van-hanh.jpg)

---

← [2. Vai trò và quyền](02-Vai-tro-va-quyen.md) · [Mục lục](Home.md#mục-lục) · [4. Trước chuyến bay (2): vùng trời và cho phép cất cánh](04-Vung-troi-va-cho-phep-cat-canh.md) →
