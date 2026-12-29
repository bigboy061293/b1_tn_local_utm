# Xếp lịch bay (bước 2c)

Theo Đặc tả B1 v0.1: F-02, Mục 4.3 (quy tắc xếp lịch), Mục 2.3 (phạm vi khai thác), AT-01. Mã: `b1/scheduling`.

## Luồng

1. **Khách nộp yêu cầu** gồm phương tiện, người điều khiển, nhóm ưu tiên 1–4, bay ngoài tầm nhìn hay không, các khối,
   và tối đa 5 ngày liên tục, mỗi ngày một hoặc nhiều khung trong 4 khung 2 giờ. Khung phải từ ngày mai đến 60 ngày tới.
   Khối chưa mở bị từ chối (6 tháng đầu chỉ Khối 1).
2. **Kiểm hồ sơ ngay** bằng dịch vụ đăng ký (`docs/registry-and-eligibility.md`):
   - đủ: cấp số `HL-YYYYMMDD-NNNN`, ghi thời điểm đến tới từng giây;
   - thiếu: cấp số tạm `TAM-YYYYMMDD-NNNN`, giữ số thứ tự (không giữ khung) 3 ngày làm việc nhưng không
     muộn hơn kỳ xếp lịch cuối trước ngày bay, **ghi lý do chặn từng mã quy tắc** vào bảng
     `scheduling.block_reason` và nhật ký truy vết. Khách bổ sung trong hạn thì nhận số chính thức **giữ nguyên thời điểm
     đến**; quá hạn thì yêu cầu hết hiệu lực. Hồ sơ vừa đủ (xác nhận giấy tờ, thiết bị, ghi CT) thì B1 tự đổi số tạm thành số
     chính thức và báo khách.

   Hồ sơ kiểm **từng khung**: giấy cũ và giấy mới nối tiếp nhau vẫn đủ. Khung đã tới mốc T − 3 thì kiểm cả bảo hiểm ngay lúc nộp
   và duyệt; khung xa hơn thì chỉ nhắc hạn phải có bảo hiểm.

   Từ chối ngay (422) khi khung đã kín (có chuyến, đủ số chuyến toàn hành lang, vùng khu vực đã chiếm khối) hoặc khách vượt **hạn
   mức**: `max_slots_per_customer_week` khung mỗi khách, mỗi khối, mỗi tuần thứ Hai đến Chủ nhật, gộp yêu cầu đang chờ và đã xếp
   (khởi điểm 8 = 40% của 20 khung; từ 1 đến 19, không ai giữ được cả tuần; Vu chốt 28/12/2026). Trưởng bộ phận sửa ở màn hình Hồ sơ,
   thẻ Cài đặt xếp lịch. Khi duyệt và ở kỳ 16:00, khung vượt hạn mức nhận lý do `QUOTA`.
3. **Kỳ xếp lịch 16:00** thứ Hai đến thứ Sáu, kể cả ngày lễ (`python -m b1.scheduling.cron`, hoặc Trưởng bộ phận bấm chạy):
   - kiểm lại mọi số tạm và mọi yêu cầu đang chờ; thiếu thì chặn và ghi lý do lần nữa;
   - nhóm ưu tiên khách khai được tính ngay (Vu chốt 2026-12-29); nhóm 1, 2 bắt buộc có căn cứ (thiếu thì 422; hồ sơ từ I-01 ghi nguồn làm căn cứ), Trưởng bộ phận đổi nhóm được
     (`POST /v1/scheduling/requests/{id}/priority`);
   - xếp theo thứ tự: nhóm ưu tiên → quyền đặt lại còn hạn → hạng khách hàng A, B, C → thời điểm đến;
   - giới hạn: chỉ khối đang mở; mỗi khối 1 chuyến mỗi khung; toàn hành lang tối đa 2 chuyến mỗi khung;
   - một phương tiện, một người điều khiển chỉ có một chuyến mỗi lúc, tính cả chuyến ở khối khác và bay khu vực
     (`AIRCRAFT_BUSY`, `PILOT_BUSY`);
   - khung được xếp tạo chuyến bay ở dịch vụ chuyến bay (trạng thái `scheduled`, chờ cho phép cất cánh);
   - lưu mọi quyết định và lý do vào `scheduling_run.decisions`, kèm mã băm đầu vào, để giải trình.
4. **Xác nhận lần cuối T − 3 ngày làm việc**: kiểm lại hồ sơ kèm bảo hiểm; thiếu thì huỷ khung, huỷ chuyến, ghi lý do.
   Sau mốc này B1 vẫn kiểm lại: mỗi kỳ xếp lịch và ngay khi hồ sơ đổi (giấy tờ bị từ chối, CT không đạt, khách bị tạm
   ngừng, đổi cấu hình). Hồ sơ hỏng thì giữ lịch, báo khách, hiện ở màn hình Hồ sơ (`GET /v1/scheduling/at-risk`), và
   chuyến không được cho phép cất cánh (điều kiện `DOSSIER`).
5. **Công khai** cho mọi tài khoản: khung còn trống (`/availability`), số thứ tự và vị trí trong hàng chờ (`/queue`),
   không lộ tên khách hàng.

Ngày làm việc: thứ Hai đến thứ Sáu trừ ngày lễ trong thông số `holidays`, dùng cho các hạn 3 ngày làm việc. Mọi thông số ở Mục 4.3 sửa được qua
`PUT /v1/scheduling/params/{key}` (Trưởng bộ phận, có nhật ký), không sửa mã.

Mỗi lúc chỉ một kỳ xếp lịch, lượt duyệt, lượt huỷ hoặc từ chối đọc và ghi chỗ đã chiếm (khoá tư vấn PostgreSQL), nên hai lượt
duyệt gửi cùng lúc không cùng chiếm một khung.

## AT-01 trên bản này

`tests/test_at01_block_incomplete.py` thử từng điều kiện chặn (8 ca thiếu hồ sơ, cộng bảo hiểm ở T − 3, cộng hồ sơ mất
hiệu lực sau khi đã có số): 100% bị chặn, không ca nào tạo chuyến bay, mọi ca có lý do đúng mã trong bảng lý do và
trong nhật ký truy vết. Chạy lại trên bản sao số ở bước 2e.

## Chưa làm, còn mở

1. **Hạn mức theo tuần:** khung nhóm 3 dành cho hạng C ≥30%; trần giữ chỗ định kỳ nhóm 2 50% và mức sử dụng tối thiểu 80%. Cần định nghĩa 4 nhóm ưu tiên của Phụ lục
   05 trước; đề xuất làm cùng bước 2d hoặc ngay sau khi có Phụ lục 05.
2. **Lịch sử sử dụng** (tiêu chí xét cuối) và **ngưỡng vắng mặt, huỷ muộn** (2 lần vắng hoặc 3 lần huỷ muộn trong 90
   ngày): cần dữ liệu cất, hạ cánh thực tế của bước 4.
3. **Nhắc việc T − 7, T − 3, T − 1**: làm ở bước 2d cùng cổng khách hàng (kênh thông báo).
4. **Giờ của 4 khung** đang là đề xuất (06:00, 08:30, 13:30, 16:00), là thông số `slot_starts`.
5. **Không đẩy lịch đã xếp:** yêu cầu ưu tiên cao đến sau không lấy lại khung đã xếp cho người khác; chỉ nhiệm vụ an ninh –
   quốc phòng (F-08, bước 5) huỷ hoặc dời hàng loạt.
6. **Chuyến trong tầm nhìn:** Đặc tả chỉ giới hạn 1 chuyến ngoài tầm nhìn mỗi khối; bản này áp 1 chuyến mỗi khối cho mọi
   chuyến cho an toàn, nới bằng thông số khi có quy tắc.

Bay khu vực ngoài hành lang (phạm vi và giờ tự khai, cùng kỳ xếp lịch): xem [area-operations.md](area-operations.md).

## Trưởng bộ phận duyệt hoặc từ chối một yêu cầu (Vu chọn 20/12/2026)

- `POST /v1/scheduling/requests/{id}/approve` (quyền xếp lịch, MFA): yêu cầu số tạm, đang chờ hoặc xếp một phần, hồ sơ đủ. B1 chạy
  bước xếp của kỳ xếp lịch **chỉ cho yêu cầu này** (`SchedulingRun.kind = approval`): khung còn chờ chưa tới giờ bắt đầu (kể cả
  hôm nay, ngày mai sau giờ chốt) được xếp ngay theo cùng giới hạn (khối mở, 1 chuyến mỗi khối, 2 chuyến toàn hành lang, nhiệm vụ,
  trạm, vùng khu vực). Ai duyệt trước được khung trước; không xét thứ tự ưu tiên, không đẩy lịch đã xếp. Hồ sơ thiếu, không còn
  khung chờ, trạng thái khác: 409. Nhật ký `scheduling.request.approve` và `scheduling.run.approval`.
- `POST /v1/scheduling/requests/{id}/reject` với `{"note": "…"}` (5–300 ký tự): yêu cầu thành `rejected`, khung chưa bay `cancelled`
  lý do `REJECTED`, chuyến đã xếp bị huỷ, ghi `block_reason` (stage `review`), báo khách. Nhật ký `scheduling.request.reject`.
- Huỷ và từ chối không động tới khung đã bay, và bị từ chối (409) khi có chuyến đã được cho phép cất cánh hoặc đang bay.
- Số tạm đã quá hạn bổ sung: duyệt trả 409 và yêu cầu chuyển `expired`.
- `GET /v1/scheduling/requests?with_missing=true` kèm `rivals`: các yêu cầu đang chờ khác cùng khung, đứng trước hay sau.
- Đổi hạng khách hàng áp cho cả yêu cầu đang chờ. Vị trí hàng chờ tính theo từng khung (`items[].position`).
- Yêu cầu không được duyệt tay vẫn do kỳ 16:00 xếp như trước.
- `POST /v1/scheduling/requests/{id}/items/{item_id}/cancel`: khách bỏ một khung, các khung khác giữ nguyên.
- Khung đã xếp bị huỷ (khách bỏ, bị từ chối, bị huỷ ở lần xác nhận cuối): khách đang có khung `not_scheduled` trùng khối và giờ nhận thông báo
  `slot_freed`. B1 không tự xếp lại.
- `with_missing=true` trả thêm `exemptions`: giấy tờ được miễn chỉ vì khách tự khai khối lượng, trạng thái thử nghiệm.
- Hạn mức tuần tính cả bay khu vực: vùng chạm khối nào thì chiếm mọi khung hành lang trùng giờ trên khối đó. Kiểm khi nộp, khi điều chỉnh, và
  khi xếp (`QUOTA`).
- `PILOT_BUSY` so mã định danh thống nhất, nên nhận ra cùng một người được hai khách cùng khai; chưa có mã thì so hồ sơ người điều khiển.
