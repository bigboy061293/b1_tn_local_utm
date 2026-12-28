# Sao lưu và khôi phục (Mục 8.2)

| Yêu cầu | Cách làm | Đo được |
|---|---|---|
| Quy tắc 3-2-1, 1 bản ngoài nơi đặt | Bản đang chạy; kho cục bộ (đĩa hoặc NAS khác thiết bị); kho đối tượng S3 ở nơi khác | Diễn tập khôi phục chỉ từ bản ngoài nơi đặt |
| Mất dữ liệu ≤15 phút (CSDL vận hành, hồ sơ chuyến bay) | WAL vào kho cục bộ liên tục (đóng đoạn sau tối đa 5 phút); kho cục bộ ra ngoài nơi đặt mỗi 5 phút | Tối đa khoảng 10 phút khi mất cả nơi đặt; tối đa 5 phút khi chỉ mất máy chủ CSDL |
| Khôi phục ≤4 giờ (phần mềm quản lý bay) | Quy trình dưới đây, có công cụ diễn tập đo giờ | `tools/backup_drill.py` |
| Diễn tập thật 6 tháng một lần | Lịch ở cuối tài liệu | Kết quả ghi vào tệp tình trạng, B1 hiện ở `GET /v1/data/backup` |
| Mã hoá AES-256 khi lưu (Mục 8.3) | Kho ngoài nơi đặt: restic (AES-256); kho cục bộ: mã hoá mức đĩa (LUKS) | |

Video (mất tối đa 24 giờ) và kho lưu trữ, phát lại khối lớn (khôi phục 24 giờ) thuộc hệ thống camera và kho đối tượng khi chốt
hạ tầng lưu trữ (D2). Khoá ký của B1 nằm ở hệ thống quản lý khoá (L9); không chép khoá vào kho sao lưu.

## Thành phần (`deploy/backup/`)

- **`postgresql-backup.conf`, `b1-archive-wal`, `50-backup.sh`:** bật lưu trữ WAL của PostgreSQL 17 vào `/backup/wal` (kho cục bộ).
  Tệp được ghi xuống đĩa rồi mới đổi tên. Bật `summarize_wal` cho bản sao gia tăng. `docker-compose.backup.yml` gắn các tệp này
  vào container CSDL.
- **`b1_backup.py`:** việc theo lịch (`b1-backup.cron`), cấu hình qua `/etc/b1/backup.env` (mẫu `backup.env.example`):
  - `db --type full|incr`: `pg_basebackup` vào `/backup/base/<nhãn>`. Bản đầy đủ chạy Chủ nhật và được kiểm bằng
    `pg_verifybackup`; bản gia tăng chạy các ngày khác (PostgreSQL 17 `--incremental`).
  - `files` (mỗi 5 phút): chép gói hồ sơ mới vào `/backup/records` (gói ghi một lần nên chỉ chép tệp mới), rồi restic chụp toàn
    bộ kho cục bộ (bản sao, WAL, gói hồ sơ) ra kho ngoài nơi đặt. restic khử trùng lặp nên mỗi lần chỉ đẩy phần mới.
  - `verify` và `prune` (hằng ngày): kiểm bản đầy đủ và kho ngoài nơi đặt. Giữ 2 chuỗi bản sao ở kho cục bộ (khoảng 2 tuần) và
    35 ngày ở kho ngoài nơi đặt.
  - Mỗi lần chạy ghi kết quả vào tệp tình trạng.
- **B1 theo dõi** (`b1/backup/`):
  - Lưu trữ WAL được đọc thẳng từ `pg_stat_archiver`.
  - Các việc khác được đọc từ tệp tình trạng (`B1_BACKUP_STATUS_FILE`).
  - B1 phát cảnh báo `BACKUP` khi một trong các điều sau xảy ra:
    - WAL hoặc gói hồ sơ ở một kho cũ quá 15 phút;
    - bản sao CSDL cũ quá 26 giờ;
    - lần chạy cuối bị lỗi.
  - Cảnh báo tự đóng khi tình trạng trở lại bình thường.
  - `GET /v1/data/backup` (Trưởng bộ phận, kỹ sư công nghệ thông tin, kiểm toán) trả tình trạng từng kho và lần diễn tập gần nhất.

## Khôi phục

Áp dụng khi mất máy chủ CSDL, có thể mất cả kho cục bộ. Còn kho cục bộ thì bỏ qua bước 1 và dùng kho cục bộ: mất tối đa 5 phút.

1. Lấy kho cục bộ từ kho ngoài nơi đặt về máy mới:
   `restic -r $B1_RESTIC_REPO restore latest:/mnt/b1-backup --target /srv/restore`.
2. Ghép chuỗi bản sao (bản đầy đủ mới nhất và các bản gia tăng sau nó, theo `b1-backup.json` trong từng thư mục):
   `pg_combinebackup /srv/restore/base/<đầy đủ> /srv/restore/base/<gia tăng>… -o /srv/pgdata`. Chủ sở hữu postgres, quyền 700.
3. Tạo `recovery.signal` trong thư mục dữ liệu. Thêm vào `postgresql.auto.conf`:
   `restore_command = 'cp /restore/wal/%f %p'` và `recovery_target_timeline = 'latest'`.
4. Chạy container CSDL với thư mục dữ liệu đó, `/restore` gắn chỉ đọc, `/backup` là kho cục bộ mới (rỗng, có `wal/`, `base/`).
   PostgreSQL phát lại hết WAL có được rồi tự mở trên nhánh thời gian mới.
5. Chép `/srv/restore/records` vào thư mục kho gói hồ sơ, chạy B1.
6. Kiểm tra:
   - Chạy `python -m b1.admin verify-audit`, kết quả phải là chuỗi nhật ký nguyên vẹn.
   - Gọi `GET /v1/records/{id}/verify` cho các gói gần nhất.
   - Mở bản đồ trực tiếp.
7. Làm ngay một bản sao đầy đủ mới (`b1_backup.py db --type full`), vì chuỗi cũ thuộc nhánh thời gian trước.
8. Telemetry, bản ghi trạm trong khoảng mất dữ liệu:
   - Trạm RIS tự gửi bù vì giữ 72 giờ tại trạm.
   - Khách gửi bù telemetry theo I-07.
   - Gói hồ sơ của chuyến bị ảnh hưởng được lập lại phiên bản mới.

## Diễn tập

`tools/backup_drill.py` chạy toàn bộ quy trình trên với đồng hồ thật. Kịch bản:

1. Dựng CSDL như khi triển khai.
2. B1 chạy có tải, gồm chuyến hạ cánh có gói hồ sơ và chuyến đang gửi telemetry.
3. Làm bản sao đầy đủ, rồi bản sao gia tăng.
4. Gây sự cố mất cả nơi đặt: xoá CSDL, kho cục bộ, kho gói hồ sơ.
5. Khôi phục chỉ từ kho ngoài nơi đặt, đo giờ khôi phục và dữ liệu mất.
6. Kiểm nhật ký kiểm toán, niêm phong gói hồ sơ, số bản ghi.

Kết quả ghi vào tệp tình trạng, nên B1 hiện được lần diễn tập gần nhất. Kết quả lần đầu trên bản sao số ở `docs/acceptance/step7-backup.md`.

Diễn tập thật 6 tháng một lần, trên máy dự phòng và kho ngoài nơi đặt thật, với dung lượng thật. Người chủ trì là kỹ sư công nghệ
thông tin; Trưởng bộ phận xác nhận kết quả. Giờ khôi phục chủ yếu phụ thuộc tốc độ tải từ kho ngoài nơi đặt và lượng WAL phải phát lại:
- 500 GB qua đường 1 Gbit/s mất khoảng 70 phút tải về;
- nếu lâu hơn 4 giờ thì giữ một máy dự phòng đọc WAL liên tục ở nơi khác.
