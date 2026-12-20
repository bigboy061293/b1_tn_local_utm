<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# 8. Sau chuyến bay

← [7. Suy giảm hệ thống](07-Suy-giam-he-thong.md) · [Mục lục](Home.md#mục-lục) · [9. Câu hỏi thường gặp](09-Cau-hoi-thuong-gap.md) →

> ▶ **Video 6:** [06-ket-thuc-chuyen-va-bao-cao.mp4](../huong-dan-su-dung/video/06-ket-thuc-chuyen-va-bao-cao.mp4) · phụ đề [06-ket-thuc-chuyen-va-bao-cao.srt](../huong-dan-su-dung/video/06-ket-thuc-chuyen-va-bao-cao.srt)

### 8.1 Hạ cánh

Phương tiện tắt động cơ liên tục 10 giây: B1 chuyển chuyến sang **đã hạ cánh**, chuyến rời bảng đang bay, ý định bay trên DSS kết
thúc (khi bật USS).

![Chuyến đã hạ cánh, rời bảng đang bay](../huong-dan-su-dung/img/kt-ha-canh.jpg)

### 8.2 Đóng khối

Trưởng bộ phận vào `/ops/`, bấm **Đóng khối** trên đợt kích hoạt rồi bấm lần nữa trong 4 giây. B1 từ chối đóng khi còn chuyến đã
cho phép hoặc đang bay trong khối. Khối về màu xám, kế hoạch sang "Đã xong".

![Khối 1 đã đóng](../huong-dan-su-dung/img/kt-dong-khoi.jpg)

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

![Báo cáo kết quả bay thử: viết mục tiêu, kết luận](../huong-dan-su-dung/img/kt-bao-cao.jpg)

![Báo cáo đã ký](../huong-dan-su-dung/img/kt-da-ky.jpg)

### 8.5 Phát lại (`/ops/replay`)

Chọn chuyến, bấm **Phát lại**: B1 mở gói (kiểm mã băm), dựng dữ liệu 10 Hz. Điều khiển: phát / dừng, tốc độ 0,1× đến 10×, kéo thanh
thời gian, nhảy tới từng sự kiện (cảnh báo, mốc lệnh, lệnh dừng, sự cố). Khoảng không có dữ liệu quá 2 giây được tô xám, ghi
"khoảng trống".

![Phát lại chuyến bay](../huong-dan-su-dung/img/kt-phat-lai.jpg)

### 8.6 Báo cáo tháng, báo cáo đột xuất

Ngày đầu tháng B1 tự lập nháp **báo cáo tháng** `BCT-YYYY-MM` (8 nhóm số liệu: chuyến, yêu cầu và lần chặn, kích hoạt khối, cảnh báo,
lệnh dừng và nhiệm vụ, sự cố, báo cáo bay thử, nhật ký truy vết). **Báo cáo đột xuất** cho kỳ tuỳ chọn, ghi ai yêu cầu và vì sao.
Viết, ký qua API `/v1/period-reports` ([Phụ lục A](Phu-luc-A-Lenh-mau-API.md)); tài khoản chỉ đọc tải được PDF.

---

← [7. Suy giảm hệ thống](07-Suy-giam-he-thong.md) · [Mục lục](Home.md#mục-lục) · [9. Câu hỏi thường gặp](09-Cau-hoi-thuong-gap.md) →
