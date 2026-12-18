# Bay khu vực ngoài hành lang (module `b1/area`)

Module dành cho phương tiện **không bị giới hạn vận hành trong phạm vi hành lang**. Khách hàng khai **phạm vi** và **thời gian**
bay ngay trong bước đăng ký và đặt lịch; B1 kiểm, xếp lịch, rồi quản lý chuyến như một chuyến hành lang.

## 1. Thừa kế nền tảng sẵn có

Module không làm lại phần nào của B1. Một yêu cầu bay khu vực là một yêu cầu bay (`scheduling.flight_request`) loại `area`;
khi được xếp lịch, vùng khách khai trở thành một **khối loại `area`** (mã `KV-xxxxxxxx`) trong dịch vụ vùng trời. Mọi phần đang
làm việc theo khối dùng lại nguyên vẹn:

| Phần sẵn có | Dùng cho bay khu vực |
|---|---|
| Hồ sơ, điều kiện chặn (F-01) | Như hành lang: giấy tờ, CT-1…8, giấy phép người điều khiển, số tạm và giữ chỗ 3 ngày làm việc |
| Số thứ tự, hàng chờ | Số chính thức `KV-YYYYMMDD-NNNN` (hành lang vẫn là `HL-…`), số tạm `TAM-…` dùng chung |
| Kỳ xếp lịch 16:00 (F-02) | Cùng một kỳ, cùng thứ tự xét: nhóm ưu tiên → quyền đặt lại → hạng khách → số thứ tự |
| Xác nhận lần cuối T − 3, nhắc việc, thông báo | Như hành lang |
| Kế hoạch kích hoạt, gói hiệp đồng (F-03, I-05) | Gói văn bản, GeoJSON, ED-269 cho vùng khu vực; văn bản ghi rõ "vùng bay khu vực ngoài hành lang" |
| Rào địa lý, cho phép cất cánh (F-04) | Ranh vùng khách khai là rào địa lý bắt buộc khi vùng được kích hoạt |
| Ý định bay F3548, ISA Remote ID F3411 (DSS) | Khối bốn chiều là vùng khách khai, không co ranh (vùng đứng riêng, có thể lõm) |
| Giám sát tuân thủ (F-06), thang dừng (F-07) | Ranh, sắp chạm ranh, trần theo vùng khai; ra ngoài vùng là vượt ranh (nguy cấp, ý định chuyển Contingent). Dừng cấp 1 (theo chuyến) và cấp 3 áp như hành lang; dừng cấp 2 vẫn theo khối hành lang, bắt cả chuyến khu vực đang ở trong khối |
| Thời tiết | Trạm quan trắc trong 15 km quanh trọng tâm vùng; xa hơn thì "thận trọng" |
| Hồ sơ chuyến, phát lại, báo cáo | Như hành lang |

Khác hành lang ở ba chỗ:
- **Không xét lệch tim tuyến và trần bao theo Km** (không có tim tuyến ngoài hành lang).
- **Không khoá xếp lịch khi mất trạm RIS**: ngoài hành lang dựa vào Network Remote ID và telemetry qua mạng di động (Đặc tả Mục 2.3).
- **Không theo 4 khung 2 giờ**: giờ bay tự khai.

## 2. Khai phạm vi và thời gian

`POST /v1/area/requests` (vai trò khách hàng), cùng các trường của yêu cầu hành lang (phương tiện, người điều khiển, nhóm ưu tiên,
ngoài tầm nhìn) cộng:

| Trường | Ý nghĩa |
|---|---|
| `name` | Tên vùng, ví dụ "Cánh đồng ấp Bến Mương" |
| `geometry` hoặc `circle` | Đa giác GeoJSON WGS84 một vòng ngoài, hoặc `{center: [kinh độ, vĩ độ], radius_m}` (B1 đổi thành đa giác 36 đỉnh bao trọn đường tròn) |
| `floor_m`, `ceiling_m` | Sàn, trần, mét so với mặt đất |
| `windows` | 1–10 khung giờ `{starts_at, ends_at}` RFC 3339; mỗi khung xếp lịch riêng như một khung hành lang |

`POST /v1/area/check`: cùng nội dung (không cần phương tiện), chỉ kiểm, không ghi gì; trả lỗi chặn, cảnh báo, ràng buộc chạm vùng
và các chuyến đã xếp trùng giờ không tách biệt (`busy`), để cổng khách hàng gợi ý chọn vùng hoặc giờ khác.

`GET /v1/area/occupancy?start&end`: công khai cho mọi tài khoản, vùng khu vực đã xếp lịch (không lộ khách hàng).

Theo dõi, kiểm lại hồ sơ, huỷ: dùng chung `/v1/scheduling/requests/{id}`; yêu cầu loại `area` có thêm mục `area`.

## 3. Kiểm khi nộp (chặn, trả 422, ghi nhật ký `area.request.submit` rejected)

- Đa giác hợp lệ: ≥3 đỉnh, ≤100 đỉnh, không tự cắt, không có lỗ, toạ độ WGS84.
- Diện tích ≤25 km², kích thước lớn nhất ≤10 km; bán kính tối thiểu 50 m.
- Sàn ≥0 m, trần ≤150 m so với mặt đất, trần cao hơn sàn ≥10 m.
- Khung giờ: 15 phút – 4 giờ, trong giờ khai thác 06:00–18:00 một ngày, từ ngày mai đến 60 ngày tới, các khung không chồng nhau.
- Rào địa lý cứng: vùng không cắt Ranh Bắc khối 4 và không nằm phía bắc của nó (dải vuông góc với đoạn rào).
- Vùng cấm bay có hình học (`restriction: PROHIBITED`): không được chạm.
- Trần bao vùng trời có hình học (ví dụ trần 600 m AMSL vùng tiếp cận Tân Sơn Nhất): trần vùng không vượt.
- Ranh giới được phép khai (tuỳ chọn): nếu có `config/corridor/area_bounds.geojson` thì vùng phải nằm trọn trong đó.

Cảnh báo (không chặn, lưu vào `area.operating_area.checks`, trả về khi nộp và trong mục `area.checks` của yêu cầu để cán bộ xem trước khi hiệp đồng):
- Dải hạn chế 10 km tính từ biên giới chưa có dữ liệu hình học: chưa kiểm được, cán bộ kiểm khi hiệp đồng.
- Chưa nạp ranh giới tỉnh.
- Vùng chạm khối hành lang hoặc lớp tham chiếu (mặt nước hồ Dầu Tiếng).

## 4. Xếp lịch

Trong kỳ 16:00, khung bay khu vực xếp chung một danh sách với khung hành lang theo thứ tự ưu tiên. Lý do không xếp:

| Mã | Khi nào |
|---|---|
| `MISSION_MODE` | Nhiệm vụ an ninh – quốc phòng trên khối hành lang chạm vùng, trùng giờ |
| `AREA_FULL` | Đã đủ `area_max_concurrent` (2) chuyến khu vực đồng thời; không tính vào 2 chuyến của hành lang |
| `AIRSPACE_TAKEN` | Không tách biệt với chuyến đã xếp (hành lang hoặc khu vực) trùng giờ |
| `AREA_TAKEN` | (chuyến hành lang) khối trùng giờ với vùng khu vực đã xếp cho yêu cầu ưu tiên hơn |

Hai vùng **tách biệt** khi tầng cách nhau ≥30 m (`area_vertical_sep_m`) hoặc ranh ngang cách nhau ≥300 m (`area_separation_m`).
Khi kích hoạt nhiệm vụ trên khối hành lang, chuyến khu vực có vùng chạm khối đó cũng bị huỷ và được quyền đặt lại.

## 5. Thông số (`PUT /v1/scheduling/params/{key}`, Trưởng bộ phận)

`area_enabled`, `area_hours`, `area_min_minutes`, `area_max_hours`, `area_max_km2`, `area_max_span_km`, `area_max_vertices`,
`area_min_radius_m`, `area_floor_min_m`, `area_ceiling_max_m`, `area_min_layer_m`, `area_separation_m`, `area_vertical_sep_m`,
`area_max_concurrent`. Giá trị ban đầu ở trên là **đề xuất**, cần chốt trong phương án an toàn và kỳ đánh giá 6 tháng.

## 6. Việc còn mở

- Cơ sở pháp lý bay ngoài hành lang (phép bay, cơ quan cấp phép) và ai duyệt vùng: hiện vùng đi qua cùng luồng hiệp đồng công văn
  như khối hành lang.
- Dữ liệu địa giới tỉnh (`area_bounds.geojson`) và đường biên giới cho dải 10 km.
- Độ cao địa hình một giá trị (`terrain_elev_m = 25`) dùng để đổi tầng: cần mô hình số độ cao cho vùng ngoài hành lang.
- Cổng khách hàng: chưa có màn hình vẽ vùng trên bản đồ (API đã sẵn sàng); I-01 (hệ thống khách hàng) chưa nhận yêu cầu khu vực.
- Phân quyền theo khu vực (Đặc tả Mục 2.3) khi mở rộng toàn tỉnh.
