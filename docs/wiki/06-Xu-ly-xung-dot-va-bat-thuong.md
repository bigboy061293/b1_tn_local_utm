<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# 6. Xử lý xung đột và tình huống bất thường

← [5. Trong chuyến bay: theo dõi](05-Theo-doi-chuyen-bay.md) · [Mục lục](Home.md#mục-lục) · [7. Suy giảm hệ thống](07-Suy-giam-he-thong.md) →

> ▶ **Video 4:** [04-xu-ly-xung-dot-va-bat-thuong.mp4](../huong-dan-su-dung/video/04-xu-ly-xung-dot-va-bat-thuong.mp4) · phụ đề [04-xu-ly-xung-dot-va-bat-thuong.srt](../huong-dan-su-dung/video/04-xu-ly-xung-dot-va-bat-thuong.srt)

### 6.1 Rào địa lý: sắp chạm ranh, vượt ranh

Còn dưới 200 m tới ranh khối đang kích hoạt: cảnh báo **Sắp chạm ranh** (ranh chung giữa hai khối cùng của chuyến không tính).
Vượt ranh: cảnh báo nguy cấp **Vượt ranh** và **B1 tự gửi lệnh LAND** một lần (nguồn "rào địa lý"), trừ khi phương tiện đã tự
chuyển LAND/RTL hoặc đã ở dưới đất. Trên bản sao số, lệnh tới phương tiện trong 0,05–0,15 s; phương tiện 15 m/s vượt ranh khoảng
32 m. Cán bộ trực theo dõi lệnh trong bảng "Lệnh tới phương tiện" và ký báo cáo sự cố B1 tự lập.

![Vượt ranh: B1 tự ra lệnh hạ cánh](../huong-dan-su-dung/img/xl-vuot-ranh.jpg)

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

![Thang dừng cấp 1: bảng xác nhận](../huong-dan-su-dung/img/xl-dung-cap1.jpg)

![Lệnh dừng khối đang hiệu lực](../huong-dan-su-dung/img/xl-dung-khoi.jpg)

### 6.4 Báo cáo sự cố

B1 **tự lập báo cáo nháp** khi có lệnh dừng, nhiệm vụ, vượt rào địa lý, lệnh quá hạn: dòng thời gian (lệnh, xác nhận, thi hành, cảnh
báo), vị trí, giới hạn đo, chuyến liên quan. **Hạn ký 10 phút** từ lúc xảy ra (đếm ngược trên trang; còn 2 phút có cảnh báo, quá
hạn thành nguy cấp). Cán bộ trực bấm **Ký…**, viết tường thuật (diễn biến, xử lý, hậu quả), đánh dấu xác nhận, **Ký và nộp**. Đã ký
thì không sửa được; cơ quan quản lý đọc được, khách không đọc được.

![Ký báo cáo sự cố](../huong-dan-su-dung/img/xl-bao-cao-su-co.jpg)

### 6.5 Nhiệm vụ an ninh – quốc phòng

Khi có văn bản yêu cầu, **Trưởng bộ phận** (đang trực, có MFA) bấm **Kích hoạt nhiệm vụ…**: số văn bản yêu cầu, cơ quan yêu cầu,
các khối (để trống là toàn hành lang), giờ kết thúc. B1 ngay lập tức:

1. huỷ mọi chuyến đã xếp, đã cho phép, bị rút cho phép trong vùng và khung giờ; yêu cầu bị huỷ được **quyền đặt lại** (xếp trước
   khi trùng khung) tới hết nhiệm vụ + 7 ngày; khách được báo;
2. ra lệnh dừng cấp 2 LAND cho từng khối (cấp 3 nếu toàn hành lang) cho mọi phương tiện đang bay trong vùng;
3. chặn kỳ xếp lịch xếp vào vùng, khung giờ nhiệm vụ.

Lệnh dừng của nhiệm vụ không gỡ riêng được. **Kết thúc nhiệm vụ…** cần văn bản xác nhận như gỡ dừng.

![Kích hoạt nhiệm vụ an ninh – quốc phòng](../huong-dan-su-dung/img/xl-nhiem-vu.jpg)

### 6.6 Tóm tắt: xung đột nào, xử lý ở đâu

| Xung đột | Phát hiện | Ai xử lý | Ở đâu |
|---|---|---|---|
| Hai yêu cầu tranh một khung | Kỳ xếp lịch 16:00 | Tự động theo thứ tự ưu tiên; khách chọn khung khác | Cổng khách hàng ([Mục 3.5](03-Ho-so-va-dat-lich.md#35-kỳ-xếp-lịch-và-xung-đột-lịch)) |
| Trùng kế hoạch kích hoạt trên một khối | Khi lập kế hoạch | Trưởng bộ phận | `/ops/` ([Mục 4.1](04-Vung-troi-va-cho-phep-cat-canh.md#41-kích-hoạt-khối-vùng-trời-trưởng-bộ-phận-ops)) |
| Ý định bay giao với USS khác | Khi gửi ý định lên DSS | Trưởng bộ phận, Bộ phận điều phối bay tầm thấp | Cảnh báo `USS_CONFLICT` ([Mục 4.2](04-Vung-troi-va-cho-phep-cat-canh.md#42-ý-định-bay-và-xung-đột-với-uss-khác-astm-f3548)) |
| Tàu bay có người lái tới gần | ADS-B tại trạm RIS | Cán bộ trực | `/ops/live` ([Mục 5.2](05-Theo-doi-chuyen-bay.md#52-xử-lý-cảnh-báo)) |
| Phương tiện lạ trong hành lang | Remote ID tại trạm | Cán bộ trực, lực lượng chức năng | `/ops/live` ([Mục 5.2](05-Theo-doi-chuyen-bay.md#52-xử-lý-cảnh-báo)) |
| Lệch tuyến, vượt ranh, vượt trần | Giám sát tuân thủ | Cán bộ trực; B1 tự hạ cánh khi vượt ranh | `/ops/live` ([Mục 6.1–6.3](#61-rào-địa-lý-sắp-chạm-ranh-vượt-ranh)) |
| Nhiệm vụ an ninh – quốc phòng | Văn bản yêu cầu | Trưởng bộ phận | `/ops/live` ([Mục 6.5](#65-nhiệm-vụ-an-ninh--quốc-phòng)) |

---

← [5. Trong chuyến bay: theo dõi](05-Theo-doi-chuyen-bay.md) · [Mục lục](Home.md#mục-lục) · [7. Suy giảm hệ thống](07-Suy-giam-he-thong.md) →
