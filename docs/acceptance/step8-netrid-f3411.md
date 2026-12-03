# Nghiệm thu bước 8e: B1 là bên cung cấp Remote ID qua bộ kiểm thử F3411-22a của InterUSS

Ngày chạy: 2026-12-03 07:25–07:32 UTC, nhánh `claude/step8e-netrid`.
Bộ kiểm thử: `uss_qualifier` của interuss/monitoring, commit `4dc36dd` (bản 0.38.0), bộ `suites.astm.netrid.f3411_22a`.

## Môi trường

Môi trường thử cục bộ của InterUSS (`build/dev/run_locally.sh`): 2 DSS InterUSS (YugabyteDB), dummy-oauth, mock_uss. Cấu hình
[`tools/uss_qualifier/b1_netrid.yaml`](../../tools/uss_qualifier/b1_netrid.yaml) lấy từ `configurations/dev/netrid_v22a.yaml`:

- bên cung cấp Remote ID được kiểm: **chỉ B1** (`b1`), nạp chuyến thử qua `/rid/injection` của B1;
- bên hiển thị dùng để quan sát: mock_uss `riddp` của InterUSS (`uss1`), đi qua DSS để tìm và hỏi B1;
- DSS: `uss1`, `uss2` (InterUSS DSS).

B1 chạy trong container `scdsc.b1.localutm`, bật USS và giao diện kiểm thử, token hệ sinh thái do dummy-oauth cấp. Chuyến thử của
bộ kiểm thử bay ở Kentland (Mỹ), vì dữ liệu chuyến thử của InterUSS cố định ở đó; B1 không ràng buộc vị trí chuyến thử.

Chạy lại: `TEST_CERTS=<monitoring>/build/test-certs CONFIG=b1_netrid tools/uss_qualifier/run.sh`.

## Kết quả

uss_qualifier chạy hết (7 phút), không lỗi thực thi. Với B1: **3.885 kiểm tra đạt, 1 trượt**. Kiểm tra trượt duy nhất là "mọi
tương tác qua https": môi trường thử chạy http. Cấu hình gốc của InterUSS liệt kê lỗi này trong danh sách được chấp nhận
(`cleartext_f3411_22a`), và bước 1 cũng gặp ở DSS và mock_uss (Mục 1 của [d1-poc-results.md](../d1-poc-results.md)).

Yêu cầu bắt buộc của bên cung cấp (`astm.f3411.v22a.service_provider#Mandatory requirements`, 34 yêu cầu): **30 đạt, 1 trượt do
môi trường, 3 bộ kiểm thử chưa tự kiểm**.

| Yêu cầu | Nội dung (tóm tắt) | Kết quả |
|---|---|---|
| NET0030 | báo người điều khiển khi telemetry thiếu trường | Đạt |
| NET0040 | báo người điều khiển khi cập nhật dưới 1 Hz | Đạt |
| NET0210 | từ chối yêu cầu không xác thực, xác thực sai | Đạt |
| NET0250 | từ chối khung nhìn quá 7 km | Đạt |
| NET0260 (thời gian đáp p95, p99; gần thời gian thực; Bảng 1 mục 1, 2, 4, 5, 6, 10, 11, 12, 16–21) | trường dữ liệu và thời gian đáp | Đạt |
| NET0270, NET0290, NET0320, NET0340 | dữ liệu trong 60 giây, điểm cuối khi mất kết nối, khung nhìn | Đạt |
| NET0500 | có bản thử thường trực | Đạt |
| NET0610 | ISA đúng vùng, đúng thời gian | Đạt |
| NET0710 (1, 2), NET0740 | API cho bên hiển thị, thông báo bên hiển thị đã đăng ký | Đạt |
| NET0220 | dùng https | **Trượt do môi trường thử** (http); hết khi triển khai có TLS |
| NET0010, NET0020, NET0620 | | Chưa kiểm: bộ kiểm thử chưa tự động kiểm ("Not implemented") |

B1 cũng đạt các mục tuỳ chọn của Bảng 1 mà bộ kiểm thử có kiểm: 1a, 1b (số sê-ri), 7 (trạng thái khai thác), 9 (Operator ID),
14, 15 (chiều cao và kiểu), 23–26 (vị trí, độ cao người điều khiển với chuyến thử có dữ liệu này).

Trạng thái tổng của báo cáo là `NotFullyVerified` cho mọi bên (cả mock_uss và DSS của InterUSS), vì còn yêu cầu chưa kiểm và lỗi
http của môi trường, không phải vì lỗi chức năng.

## Lỗi tìm ra và đã sửa trong bước này

Lần chạy đầu (06:25) đã đạt như trên. Các lỗi dưới đây tìm ra khi chạy AT-05 qua đường telemetry thật, đã sửa và chạy lại bộ kiểm
thử trên mã cuối (lần chạy này):

| Lỗi | Sửa |
|---|---|
| Đọc sai kiểu `gnss.fixType` của I-07 (chuỗi), lỗi khi ghi Remote ID làm hỏng cả lần nhận telemetry | Đọc đúng kiểu; lỗi phần Remote ID không còn làm mất mẫu telemetry |
| UAS ID của chuyến thật lấy từ thông tin chuyến giám sát chuyển (không có), nên `serial_number` rỗng | Lấy từ mẫu telemetry |
| Ý định bay và ISA của lần chạy trước còn ở DSS sau khi dựng lại CSDL: ý định cũ làm B1 tự chặn chuyến mới | B1 xoá ý định mồ côi của mình khi khảo sát vùng, quét ISA mồ côi mỗi 5 phút |

Bộ F3548 chạy lại trên mã cuối (07:32 UTC, `CONFIG=b1_f3548`) để kiểm thay đổi về ý định mồ côi không làm hỏng phần đã đạt ở
bước 8d: B1 846 kiểm tra đạt, 0 trượt; trượt còn lại chỉ là "DSS không có địa chỉ công khai" của hai DSS cục bộ, như bước 8d.

## Còn lại

- Chạy với DSS, máy chủ cấp quyền và tên miền thật có TLS (NET0220).
- Máy chủ cấp quyền thật phải cấp cho B1 `rid.service_provider` và `rid.display_provider` (tìm ISA để dọn ISA mồ côi).
- Vai trò bên hiển thị của B1 chưa làm (xem [netrid-f3411.md](../netrid-f3411.md)).
