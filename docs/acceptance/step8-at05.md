# Nghiệm thu AT-05 trên bản sao số: Network Remote ID toàn tuyến qua USS của B1

Ngày chạy: 2026-12-03, nhánh `claude/step8e-netrid`. Số liệu gốc: [`step8-at05.json`](step8-at05.json).
Công cụ: [`tools/at05_netrid_twin.py`](../../tools/at05_netrid_twin.py).

**AT-05** (Đặc tả Mục 11): "Định danh toàn tuyến: Network Remote ID ≥1 Hz trên 100% chiều dài; tỷ lệ đối chiếu ghi vào báo cáo".

**Kết quả: qua trên bản sao số.** Một bên hiển thị độc lập thấy chuyến bay ở **1.823/1.823 giây (100%)** trên toàn bộ 54,71 km,
không đoạn Km nào hở; mỗi giây đều có vị trí mới (≥1 Hz); **tỷ lệ đối chiếu 100%**.

## Cách chạy

Khác lần thử khái niệm ở bước 1 ([d1-poc-results.md](../d1-poc-results.md) Mục 4, bên cung cấp là mock_uss), lần này **B1 là
bên cung cấp Remote ID** và dữ liệu đi đúng đường vận hành:

1. Chuẩn bị qua API của B1 (bản B1 mới, CSDL mới): nhà khai thác hồ sơ đầy đủ, cả 4 khối hiệp đồng và kích hoạt, một chuyến của
   bản sao số dùng cả 4 khối. Trực ban an toàn cho phép cất cánh; B1 chỉ cho phép khi DSS đã nhận ý định bay F3548 của chuyến
   (điều kiện `USS_INTENT`).
2. Phương tiện của bản sao số bay hết tim tuyến 54,71 km ở 30 m/s, cao 120 m AGL (1.824 giây), gửi telemetry I-07 qua HTTPS
   5 Hz theo đồng hồ thật (9.120 mẫu, B1 nhận đủ). Cất cánh 10 giây sau khi được phép.
3. B1 tự đăng ký 4 ISA (mỗi khối một ISA) lên DSS InterUSS và trả Remote ID từ telemetry.
4. Bên hiển thị là mock_uss `riddp` của InterUSS (không phải mã B1): mỗi giây hỏi khung nhìn 0,9 × 0,9 km quanh phương tiện,
   tự tìm ISA của B1 qua DSS và hỏi `GET /rid/v2/uss/flights` của B1, như màn hình giám sát của một USS khác. Bắt đầu hỏi
   1 giây sau mẫu telemetry đầu tiên. Cứ 30 giây hỏi thêm định danh của chuyến (`/display_data/{id}`, B1 trả
   `GET /rid/v2/uss/flights/{id}/details`).

Môi trường: môi trường thử cục bộ của InterUSS (2 DSS InterUSS trên YugabyteDB, dummy-oauth, mock_uss), B1 trong container
`scdsc.b1.localutm`. Chạy lại: xem [netrid-f3411.md](../netrid-f3411.md) mục Kết quả.

## Số liệu

| Chỉ số | Kết quả | Chỉ tiêu |
|---|---|---|
| Số giây bên hiển thị thấy chuyến / số giây đã hỏi | **1.823 / 1.823 (100%)**, không đoạn hở | 100% chiều dài |
| Số giây có vị trí mới so với giây trước | 100% | ≥1 Hz |
| Độ trễ dữ liệu khi hiển thị, p50 / p95 / lớn nhất | 0,13 s / 0,22 s / 0,45 s | ≤3 s (giám sát) |
| Sai số vị trí hiển thị so với telemetry đã gửi, p95 | 0,01 m | |
| Thời gian một truy vấn của bên hiển thị, p95 | 187 ms | |
| Đối chiếu vị trí: số giây vị trí hiển thị cách telemetry ≤100 m | 1.823 / 1.823 (100%) | |
| Đối chiếu định danh: UAS ID bên hiển thị thấy khớp phương tiện đã đăng ký | 60 / 60 lần hỏi (100%) | |
| **Tỷ lệ đối chiếu** (vị trí × định danh) | **100%** | ghi vào báo cáo |

So với thử khái niệm (mock_uss): độ trễ p95 giảm từ 0,70 s xuống 0,22 s, vì B1 nhận telemetry trực tiếp, không phải duyệt telemetry
nạp sẵn.

Độ trễ dữ liệu = lúc bên hiển thị trả kết quả trừ nhãn thời gian của điểm telemetry đã gửi khớp vị trí hiển thị nhất (API quan sát
không trả nhãn thời gian). Ngưỡng đối chiếu vị trí 100 m là `B1_RID_MISMATCH_M`, cùng ngưỡng B1 dùng để đối chiếu Broadcast Remote
ID với telemetry.

## Vòng đời ISA

- Trong chuyến: 4 ISA của B1, mỗi khối một ISA, có từ trước khi cất cánh; chuyển khối không làm hở giây nào.
- Sau khi hạ cánh: B1 giữ ISA tới khi điểm cuối cũ hơn 60 giây rồi xoá (NET0610). Lần chạy ngắn 2 km (cùng công cụ,
  `--max-km 2`) kiểm riêng việc này qua DSS: lúc hạ cánh còn 1 ISA của B1 ở điểm cuối, **ISA bị xoá 60,2 giây** sau mẫu telemetry
  cuối. Chuyến đạt 100% số giây và đối chiếu 100%.
- Tìm ra khi chạy và đã sửa: sau khi dựng lại CSDL của B1, ý định bay và ISA của lần chạy trước còn ở DSS mang địa chỉ B1. Ý định
  cũ làm B1 tự chặn chuyến mới (không hỏi được chi tiết từ chính mình). Nay B1 xoá ý định mồ côi khi khảo sát vùng và quét ISA mồ
  côi trên các khối mỗi 5 phút. Tình huống này cũng xảy ra khi khôi phục CSDL từ bản sao lưu.

## Ghi chú

- Cuối tuyến, tim tuyến chạm ranh ngoài của Khối 4 nên giám sát báo `GEOFENCE_NEAR`, `BOUNDARY` (và thang dừng gửi lệnh LAND)
  trong 6 giây cuối; sau khi telemetry dừng có thêm `TELEMETRY_STALE` và `RID_SLOW`. Đây là hành vi đúng của giám sát với hình
  học bản sao số, không ảnh hưởng số đo Remote ID. Thử khái niệm ở bước 1 cũng bay tới cùng điểm cuối.
- Lỗi tìm ra ở lần chạy thử 2 km, đã sửa trước lần chạy toàn tuyến: B1 đọc sai kiểu `gnss.fixType` của I-07 (chuỗi) nên lỗi khi ghi
  Remote ID và làm hỏng cả lần nhận telemetry (nay lỗi Remote ID không làm mất mẫu telemetry); UAS ID của chuyến lấy từ mẫu
  telemetry thay vì từ thông tin chuyến mà giám sát chuyển (không có UAS ID).
- Chưa thử: hai phương tiện đồng thời, và chạy trên hạ tầng thật có TLS (NET0220).
