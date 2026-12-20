<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# 5. Trong chuyến bay: theo dõi

← [4. Trước chuyến bay (2): vùng trời và cho phép cất cánh](04-Vung-troi-va-cho-phep-cat-canh.md) · [Mục lục](Home.md#mục-lục) · [6. Xử lý xung đột và tình huống bất thường](06-Xu-ly-xung-dot-va-bat-thuong.md) →

> ▶ **Video 3:** [03-theo-doi-chuyen-bay.mp4](../huong-dan-su-dung/video/03-theo-doi-chuyen-bay.mp4) · phụ đề [03-theo-doi-chuyen-bay.srt](../huong-dan-su-dung/video/03-theo-doi-chuyen-bay.srt)

### 5.1 Bản đồ trực tiếp `/ops/live`

- **Bản đồ** vẽ từ hình học khối, không cần nền bản đồ ngoài (chạy được trong mạng vận hành kín). Mũi tên xanh: chuyến tuân thủ;
  đỏ: không tuân thủ hoặc có cảnh báo nguy cấp; mờ: mẫu cũ hơn 2 giây. Dải trong: **vùng bình thường ±500 m**; dải ngoài: **vùng
  dự phòng ±750 m** quanh tim tuyến (giá trị demo, chờ D6). Hình thoi: tàu bay có người lái (ADS-B) kèm vòng sai số; chấm cam:
  Remote ID lạ; ô vuông: trạm RIS.
- **Cảnh báo đang mở**: nguy cấp lên đầu, kèm giờ và mô tả.
- **Chuyến đang bay**: km trên tuyến, độ lệch ngang, độ cao so với mặt đất, pin, đường truyền điều khiển, trạm phủ, tuổi mẫu; nút
  **Dừng** (thang dừng cấp 1).
- **Thang dừng, Lệnh tới phương tiện, Nhiệm vụ an ninh – quốc phòng, Báo cáo sự cố** ([Mục 6](06-Xu-ly-xung-dot-va-bat-thuong.md)).
- **Trạm RIS**: mức suy giảm từng trạm và thời tiết đo tại trạm ([Mục 7](07-Suy-giam-he-thong.md)).
- Dòng chữ nhỏ dưới bản đồ cho biết cảnh báo gần nhất hiện sau bao nhiêu mili giây tính từ giờ nguồn (yêu cầu ≤2 giây).

Vị trí cập nhật 5 lần mỗi giây. Nguồn: telemetry của trạm điều khiển (I-07), Broadcast Remote ID và ADS-B thu tại trạm RIS (I-06),
Network Remote ID (F3411). Hệ thống **chỉ nhận biết giao thông hợp tác**.

![Bản đồ trực tiếp](../huong-dan-su-dung/img/live-tong-quan.jpg)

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
| Chặng suy giảm, Trạm RIS, Trạm chưa áp cắt giảm | Cảnh báo | Suy giảm L1–L4 ([Mục 7](07-Suy-giam-he-thong.md)) | Theo [Mục 7](07-Suy-giam-he-thong.md) |
| Hạn báo cáo sự cố / Hạn ký báo cáo bay thử | Cảnh báo / Nguy cấp | Sắp hoặc đã quá hạn ký | Ký báo cáo |
| `USS_CONFLICT` | Cảnh báo | Ý định bay giao với ý định của USS khác ([Mục 4.2](04-Vung-troi-va-cho-phep-cat-canh.md#42-ý-định-bay-và-xung-đột-với-uss-khác-astm-f3548)) | Phối hợp dời chuyến |

![Cảnh báo tàu bay có người lái](../huong-dan-su-dung/img/live-tau-bay-co-nguoi-lai.jpg)

![Cảnh báo lệch tuyến](../huong-dan-su-dung/img/live-lech-tuyen.jpg)

### 5.3 Tài khoản chỉ đọc

Cơ quan quản lý, Kiểm toán, Bộ phận điều phối bay tầm thấp mở được cùng các màn hình `/ops/` nhưng không có nút thao tác. Hệ thống
của tỉnh và cơ quan quản lý đọc dữ liệu qua **API chỉ đọc I-03** (`/oversight/v1/snapshot`, `/blocks`, `/flights`), không có dữ liệu
cá nhân. Network Remote ID (F3411) cho bên hiển thị được B1 cung cấp qua DSS.

![Màn hình chỉ đọc của cơ quan quản lý](../huong-dan-su-dung/img/live-chi-doc.jpg)

---

← [4. Trước chuyến bay (2): vùng trời và cho phép cất cánh](04-Vung-troi-va-cho-phep-cat-canh.md) · [Mục lục](Home.md#mục-lục) · [6. Xử lý xung đột và tình huống bất thường](06-Xu-ly-xung-dot-va-bat-thuong.md) →
