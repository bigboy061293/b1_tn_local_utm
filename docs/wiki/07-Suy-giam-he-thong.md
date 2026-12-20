<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->

# 7. Suy giảm hệ thống

← [6. Xử lý xung đột và tình huống bất thường](06-Xu-ly-xung-dot-va-bat-thuong.md) · [Mục lục](Home.md#mục-lục) · [8. Sau chuyến bay](08-Sau-chuyen-bay.md) →

> ▶ **Video 5:** [05-suy-giam-he-thong.mp4](../huong-dan-su-dung/video/05-suy-giam-he-thong.mp4) · phụ đề [05-suy-giam-he-thong.srt](../huong-dan-su-dung/video/05-suy-giam-he-thong.srt)

| Mức trạm | Nghĩa | B1 làm gì | Cán bộ trực làm gì |
|---|---|---|---|
| L0 | Bình thường: cáp quang, điện lưới | Video 4K | — |
| L1 | Đường truyền 4G/5G | Gửi chính sách cắt giảm: video 1080p ≤2 Mbit/s, giữ dữ liệu an toàn 150 kbit/s | Theo dõi; không cần dừng |
| L2 | Mất trạm (không gửi trạng thái quá 5 s) | **Khoá xếp lịch chuyến mới** ở các khối giáp trạm (dải đỏ "Khoá xếp lịch chuyến mới"); cảnh báo **Chặng suy giảm** cho chuyến đang bay trong các khối đó | Cân nhắc cho hạ cánh nếu không còn giám sát chặng; báo kỹ sư vô tuyến và mạng |
| L3 | Máy chủ trung tâm hỏng | Trạm tự lưu dữ liệu (72 giờ), có màn hình tối thiểu tại trạm (chỉ xem); khi trung tâm chạy lại, trạm gửi bù giữ nhãn thời gian gốc | Theo phương án vận hành khi mất trung tâm |
| L4 | Trạm chạy lưu điện | Tắt video, camera, giám sát phổ; cảnh báo **Chặng suy giảm** nếu thời gian lưu điện còn lại ít hơn thời gian bay còn lại của chuyến trong chặng | Cân nhắc rút ngắn chuyến |

Dữ liệu an toàn (ADS-B, Remote ID, telemetry) **không bao giờ bị cắt**. Trạm chưa áp chính sách sau 30 giây: cảnh báo "Trạm chưa
áp cắt giảm". Trạm hoạt động lại: B1 tự gỡ khoá và đóng cảnh báo.

![L1: RIS-3 chuyển 4G/5G](../huong-dan-su-dung/img/sg-l1.jpg)

![L2: mất RIS-2, khoá xếp lịch khối giáp trạm](../huong-dan-su-dung/img/sg-l2.jpg)

**Lỗi của chính hệ thống** (máy chủ chậm, hỏng, CSDL, sao lưu, độ trễ) do Prometheus, Alertmanager và Grafana theo dõi và báo cho
kỹ sư CNTT (`docs/ops-monitoring.md`); màn hình vận hành chỉ hiện cảnh báo an toàn bay. Sao lưu và khôi phục:
`docs/backup-restore.md`.

---

← [6. Xử lý xung đột và tình huống bất thường](06-Xu-ly-xung-dot-va-bat-thuong.md) · [Mục lục](Home.md#mục-lục) · [8. Sau chuyến bay](08-Sau-chuyen-bay.md) →
