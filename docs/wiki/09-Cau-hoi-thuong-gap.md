<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# 9. Câu hỏi thường gặp

← [8. Sau chuyến bay](08-Sau-chuyen-bay.md) · [Mục lục](Home.md#mục-lục) · [Phụ lục A. Lệnh mẫu cho thao tác qua API](Phu-luc-A-Lenh-mau-API.md) →

**Khách gửi yêu cầu nhưng chỉ nhận số tạm?** Hồ sơ còn thiếu (xem "Lịch sử chặn"). Bổ sung trong 3 ngày làm việc rồi bấm "Kiểm lại
hồ sơ"; thời điểm đến được giữ nguyên.

**Cho phép cất cánh bị 409?** Đọc danh sách `failed` trong phản hồi: thường gặp là khối chưa kích hoạt phủ khung giờ, Trưởng bộ phận
chưa có ca trực, người ký chưa đăng nhập lại trong 10 phút, một mục danh mục chưa đạt, hoặc còn xung đột USS.

**Không đóng được khối?** Còn chuyến đã cho phép hoặc đang bay trong khối. Kiểm bảng "Chuyến đang bay" và trạng thái chuyến.

**Đã gỡ dừng mà phương tiện vẫn đứng yên?** Gỡ dừng không ra lệnh bay tiếp; người điều khiển quyết định. Chuyến bị rút cho phép phải
được cho phép cất cánh lại.

**Màn hình báo "chỉ xem, không thao tác được"?** Tài khoản chưa xác thực đa yếu tố, hoặc vai trò chỉ đọc.

**Thời gian trên màn hình theo múi giờ nào?** Giờ Việt Nam (UTC+7). API trả giờ UTC (ISO 8601).

---

← [8. Sau chuyến bay](08-Sau-chuyen-bay.md) · [Mục lục](Home.md#mục-lục) · [Phụ lục A. Lệnh mẫu cho thao tác qua API](Phu-luc-A-Lenh-mau-API.md) →
