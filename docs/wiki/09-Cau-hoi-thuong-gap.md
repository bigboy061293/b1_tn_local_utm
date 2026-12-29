<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# 9. Câu hỏi thường gặp

← [8. Sau chuyến bay](08-Sau-chuyen-bay.md) · [Mục lục](Home.md#mục-lục) · [Phụ lục A. Lệnh mẫu cho thao tác qua API](Phu-luc-A-Lenh-mau-API.md) →

**Khách gửi yêu cầu nhưng chỉ nhận số tạm?** Hồ sơ còn thiếu (xem "Lịch sử chặn"). Bổ sung trước hạn ghi trên yêu cầu; đủ
là B1 tự đổi sang số chính thức, thời điểm đến được giữ nguyên.

**Có yêu cầu mới, Trưởng bộ phận duyệt ở đâu?** Mở `/ops/registry`, thẻ "Việc cần làm": xác nhận giấy tờ, thiết bị còn thiếu; hồ
sơ đủ thì bấm **Duyệt…** để xếp lịch ngay, hoặc **Từ chối…** kèm lý do. Không duyệt thì kỳ xếp lịch 16:00 tự xếp ([Mục 3.3](03-Ho-so-va-dat-lich.md#33-nộp-giấy-tờ-khách-hàng-và-xác-nhận-trưởng-bộ-phận)).

**Đặt khung ngày mai nhưng không được xếp, lý do "Đã qua khung"?** Đặt sau 16:00 hoặc vào thứ Bảy, Chủ nhật: không còn kỳ xếp lịch nào
trước ngày bay ([Mục 3.4](03-Ho-so-va-dat-lich.md#34-đặt-lịch-bay-khách-hàng)).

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

---

← [8. Sau chuyến bay](08-Sau-chuyen-bay.md) · [Mục lục](Home.md#mục-lục) · [Phụ lục A. Lệnh mẫu cho thao tác qua API](Phu-luc-A-Lenh-mau-API.md) →
