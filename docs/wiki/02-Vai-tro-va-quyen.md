<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# 2. Vai trò và quyền

← [1. Đọc tài liệu này thế nào](Home.md) · [Mục lục](Home.md#mục-lục) · [3. Trước chuyến bay (1): hồ sơ và đặt lịch](03-Ho-so-va-dat-lich.md) →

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

---

← [1. Đọc tài liệu này thế nào](Home.md) · [Mục lục](Home.md#mục-lục) · [3. Trước chuyến bay (1): hồ sơ và đặt lịch](03-Ho-so-va-dat-lich.md) →
