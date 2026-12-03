# Network Remote ID theo ASTM F3411-22a

Bước 8e của [đối chiếu phiên bản đầu tiên](v1-readiness.md). Theo D1, USS hành lang của B1 (xem [uss-f3548.md](uss-f3548.md))
cũng là **bên cung cấp Remote ID** (Service Provider) cho mọi chuyến trong hành lang. Đặc tả Mục 5.1: Network Remote ID là nguồn
chính trên toàn tuyến, ≥1 Hz cho mọi chuyến đã xếp lịch, mô hình dữ liệu F3411-22a.

Mã ở `b1/rid/`. Bật cùng USS (`B1_USS_ENABLED`), dùng chung DSS, máy chủ cấp quyền và khoá kiểm token hệ sinh thái.

## Nguồn dữ liệu

Telemetry I-07 của chuyến (HTTPS, MQTT, MAVLink) đi qua giám sát (`MonitorService.on_sample`), giám sát chuyển cho
`RidService.observe`. B1 giữ tối đa 5 điểm mỗi giây (`B1_RID_MIN_INTERVAL_S`, mặc định 0,2 s) và 70 giây gần nhất trong bộ nhớ.
Phiên kiểm tra CT không phát Remote ID. Lỗi trong phần Remote ID được ghi nhật ký, không làm mất mẫu telemetry.

| Trường F3411 | Lấy từ |
|---|---|
| `position.lat`, `lng` | vị trí telemetry |
| `position.alt` (W84) | độ cao AMSL + `B1_GEOID_UNDULATION_M` (**giá trị tạm 0 m**, như ý định bay) |
| `position.height` | độ cao so với mặt đất, `GroundLevel` |
| `accuracy_h` | HDOP × 5 m (ước lượng 95%); không có định vị 3D thì `HAUnknown` |
| `accuracy_v`, `speed_accuracy` | `VAUnknown`, `SAUnknown` (I-07 chưa có trường này) |
| `track`, `speed`, `vertical_speed` | vận tốc telemetry; thiếu thì giá trị "không biết" của F3411 (361, 255, 63) |
| `operational_status` | `Airborne` khi động cơ bật, không thì `Ground` |
| `timestamp_accuracy` | `B1_RID_TIMESTAMP_ACCURACY_S` (mặc định 0,1 s) |
| `id` của chuyến | uuid5 từ mã chuyến B1: không lộ mã nội bộ, cố định trong một chuyến |
| `uas_id.serial_number` | UAS ID trong telemetry (số sê-ri ANSI/CTA-2063-A) |
| `uas_id.registration_id` | số đăng ký Việt Nam của phương tiện (Thông tư 78/2026/TT-BCA) |
| `operator_id` | mã định danh thống nhất của khách hàng |
| `operation_description` | "Hành lang Tây Ninh" + số yêu cầu bay |

Cách ghi số đăng ký Việt Nam trong Remote ID còn chờ Bộ Công an (Đặc tả Mục 12). Vị trí người điều khiển chưa có nguồn nên chưa
gửi.

## Vùng dịch vụ nhận dạng (ISA)

Vòng đồng bộ (`RidService.tick`, cùng nhịp với USS, mặc định 5 s):

| Chuyến B1 | ISA |
|---|---|
| cleared, airborne | một ISA cho mỗi khối chuyến dùng: đa giác khối, sàn và trần khối theo W84, hết hạn ở giờ kết thúc dự kiến (ít nhất bây giờ + `B1_RID_ISA_HORIZON_MIN` = 30 phút) + 60 s; gần hết hạn thì kéo dài |
| landed, closed, cancelled, suspended | giữ tới khi điểm cuối cũ hơn 60 giây (NET0610), rồi xoá |

ISA dùng đa giác khối thật (không co vào như ý định bay) vì ISA của hai bên cung cấp chồng nhau không phải xung đột. Mỗi lần tạo,
sửa, xoá ISA, B1 gửi thông báo cho mọi bên hiển thị đã đăng ký theo dõi vùng đó (`POST {url}/uss/identification_service_areas/{id}`).
ISA lưu ở bảng `rid.service_area`. DSS lỗi thì ghi `last_error` và lần sau thử lại.

Mỗi 5 phút B1 tìm ISA trên từng khối và xoá ISA mang địa chỉ của B1 mà CSDL không biết hoặc đã kết thúc (sau khi khôi phục CSDL
từ bản sao lưu, hoặc lần xoá trước không tới DSS), để DSS không chỉ bên hiển thị tới chuyến không còn. Tìm ISA cần phạm vi
`rid.display_provider`, nên máy chủ cấp quyền phải cấp cho B1 cả `rid.service_provider` lẫn `rid.display_provider`.

## API cho bên hiển thị

| Đường dẫn | Phạm vi | Ghi chú |
|---|---|---|
| `GET /rid/v2/uss/flights?view=lat1,lng1,lat2,lng2&recent_positions_duration=` | `rid.display_provider` | khung nhìn có đường chéo quá 7 km thì 413; chỉ trả điểm trong 60 giây gần nhất |
| `GET /rid/v2/uss/flights/{id}/details` | `rid.display_provider` | định danh của chuyến |

`uss_base_url` B1 ghi vào ISA là `B1_USS_BASE_URL` + `/rid/v2`. Chọn điểm như mock_uss của InterUSS: điểm trong khung nhìn, cộng
điểm liền trước khi chuyến đi vào và điểm liền sau khi đi ra. Khi mất telemetry, B1 vẫn trả điểm cuối cùng kèm nhãn thời gian
của nó trong 60 giây để bên hiển thị thấy chuyến mất kết nối (NET0320).

Màn hình điều hành 55 km của B1 đọc thẳng dữ liệu nội bộ (`/ops/live`), không đi qua API này, vì F3411 giới hạn khung nhìn của
bên hiển thị ở 7 km (Đặc tả Mục 5.1).

## Báo người điều khiển (NET0040)

Chuyến đang bay mà 10 giây gần nhất có dưới 80% số giây đạt ≥1 Hz (trung bình trượt 3 giây, như bộ kiểm thử InterUSS): mở
cảnh báo `RID_SLOW` (mức cảnh báo) của giám sát, đóng khi đủ lại. Mất telemetry hẳn thì cảnh báo mất telemetry của giám sát lo.

## Giao diện kiểm thử InterUSS

`/rid/injection/tests/{test_id}` (PUT, DELETE), `/rid/injection/user_notifications` (phạm vi `rid.inject_test_data`), chỉ khi
`B1_USS_TEST_INTERFACE=true` (vận hành thật thì kiểm cấu hình chặn khởi động). Chuyến thử nạp sẵn telemetry, B1 "phát" dần theo
nhãn thời gian, đăng ký ISA bằng cùng hàm `_put_isa` và trả dữ liệu bằng cùng hàm chọn điểm với chuyến thật. Telemetry thiếu trường
bắt buộc bị bỏ và ghi thông báo cho người điều khiển (NET0030).

## Kết quả

- **uss_qualifier F3411-22a** ([biên bản](acceptance/step8-netrid-f3411.md)): B1 đạt 30/34 yêu cầu bắt buộc của bên cung cấp, 0
  trượt do chức năng. NET0220 trượt vì môi trường thử chạy http (cùng lý do ở bước 1, được chấp nhận trong cấu hình gốc của
  InterUSS); NET0010, NET0020, NET0620 bộ kiểm thử chưa tự động kiểm.
- **AT-05 trên bản sao số** ([biên bản](acceptance/step8-at05.md)).

Chạy lại:

    TEST_CERTS=<monitoring>/build/test-certs CONFIG=b1_netrid tools/uss_qualifier/run.sh
    B1_ONLY=1 TEST_CERTS=... tools/uss_qualifier/run.sh      # dựng B1 trong mạng thử, rồi
    B1_DATABASE_URL=postgresql+psycopg://b1:b1@localhost:5432/b1_ussq python tools/at05_netrid_twin.py --base http://<IP b1-uss>

## Còn lại trước vận hành

- TLS và tên miền thật cho B1, DSS, máy chủ cấp quyền (NET0220).
- Hằng số geoid và địa hình thật (như ý định bay).
- Vai trò bên hiển thị (Display Provider) của B1 cho phương tiện của USS khác trong hành lang: chưa làm. Theo Đặc tả, mọi phương
  tiện trong hành lang dùng thiết bị Network Remote ID do hành lang cấp hoặc chấp thuận, dữ liệu đi qua B1.
