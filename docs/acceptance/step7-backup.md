# Bước 7, sao lưu và khôi phục: diễn tập trên bản sao số

Chạy 2026-12-02T16:24:31 → 16:27:48 (UTC) bằng `tools/backup_drill.py --load-s 180 --push-every 60`. Số liệu đầy đủ ở
`step7-backup.json`.

**Cấu hình**

- CSDL: postgis/postgis:17-3.5 cùng cấu hình `deploy/backup/`.
- Kho ngoài nơi đặt: một kho S3 giả lập chạy riêng.
- Việc `files` chạy mỗi 60 giây thay cho 5 phút, để có nhiều lần đẩy trong thời gian ngắn.

**Kịch bản sự cố:** mất cả máy chủ CSDL, kho cục bộ và kho gói hồ sơ. Hệ thống khôi phục chỉ từ kho ngoài nơi đặt.

| Tiêu chí (Mục 8.2) | Kết quả | Đạt |
|---|---|---|
| Khôi phục phần mềm quản lý bay ≤4 giờ | 4,4 s từ lúc công bố sự cố tới khi B1 chạy trên dữ liệu khôi phục (CSDL nhỏ, xem dưới) | Có |
| Mất dữ liệu CSDL vận hành ≤15 phút | 90,3 s (mẫu telemetry cuối trước sự cố 16:27:41,1; sau khôi phục 16:26:10,8) | Có |
| Hồ sơ chuyến bay | 1/1 gói khôi phục, kiểm niêm phong đạt (mã băm, chữ ký B1, từng tệp) | Có |
| Nhật ký kiểm toán | chuỗi nguyên vẹn, 42 bản ghi | Có |
| Có bản ngoài nơi đặt | khôi phục hoàn toàn từ kho ngoài nơi đặt | Có |

## Diễn biến

| Giờ (UTC) | Sự kiện |
|---|---|
| 16:24:37 | CSDL chạy, B1 chạy, có dữ liệu ban đầu |
| 16:24:39 | Bản sao đầy đủ `20261202T162437Z-full` (kiểm bằng pg_verifybackup) |
| 16:25:36 | Chuyến A hạ cánh, B1 tự lập gói hồ sơ; chuyến B gửi telemetry 2 Hz liên tục |
| 16:26:12 | Bản sao gia tăng `20261202T162611Z-incr` |
| 16:27:42 | Sự cố; lần đẩy ra ngoài nơi đặt gần nhất cách đó 59 s |
| 16:27:46 | B1 chạy lại trên dữ liệu khôi phục |

Trước sự cố, `GET /v1/data/backup` báo không có vấn đề: WAL lưu cách đây 30 s, WAL ở kho ngoài nơi đặt cách đây 58 s.

## Các bước khôi phục

| Bước | Giây |
|---|---|
| Lấy kho cục bộ từ kho ngoài nơi đặt (restic, 206 MB, 159 MB/s) | 1,3 |
| Ghép chuỗi bản sao (pg_combinebackup: đầy đủ và gia tăng) | 1,2 |
| Phát lại WAL, CSDL mới nhận kết nối (nhánh thời gian 2) | 0,7 |
| Trả kho gói hồ sơ | 0,0 |
| Chạy B1 | 1,2 |

## Đánh giá

- **Bảng thay đổi:** chỉ có `telemetry.sample` (446 → 271 mẫu), là phần telemetry trong khoảng mất dữ liệu. 41 bảng còn lại khớp
  hoàn toàn với lúc sự cố.
- **Mức mất dữ liệu:** bị chặn bởi `archive_timeout` (60 s) cộng chu kỳ đẩy ra ngoài nơi đặt. Ở lần chạy này chu kỳ là 60 s,
  mất 90 s. Khi triển khai thật chu kỳ là 5 phút, nên mất tối đa khoảng 6 phút, vẫn dưới 15 phút. Nếu chỉ mất máy chủ CSDL mà
  còn kho cục bộ thì mất tối đa 60 s.
- **Giờ khôi phục:** ở đây rất ngắn vì CSDL nhỏ. Ở quy mô thật, phần lớn thời gian là tải từ kho ngoài nơi đặt và phát lại WAL.
  Phải đo lại ở lần diễn tập thật 6 tháng một lần, với dung lượng và đường truyền thật (xem `docs/backup-restore.md`).
