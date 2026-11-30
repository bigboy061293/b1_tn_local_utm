# Thang dừng 3 cấp, nhiệm vụ an ninh – quốc phòng, rào địa lý, báo cáo sự cố (bước 5)

Theo Đặc tả B1 v0.1: F-07 (thang dừng), F-08 (nhiệm vụ an ninh – quốc phòng), F-09 (báo cáo sự cố), AT-02, AT-07, AT-08.
Mã: `b1/control` (lệnh, lệnh dừng, nhiệm vụ), `b1/incidents`, quy tắc rào địa lý trong `b1/monitoring/rules.py`.
Biên bản chạy trên bản sao số: [`acceptance/step5.md`](acceptance/step5.md).

```
Cán bộ trực / Trưởng bộ phận ──▶ lệnh dừng (cấp 1, 2, 3) ─┐
Trưởng bộ phận ──▶ nhiệm vụ ──▶ huỷ lịch + lệnh dừng khối ┼─▶ control.command ──ký JWS──▶ HTTPS hỏi vòng / MQTT / MAVLink
Giám sát: vượt ranh khối ──▶ lệnh tự động (LAND) ─────────┘          ▲                         │
                                                                     │ xác nhận ◀──────────────┘ trạm điều khiển của khách
                                       telemetry ──▶ kiểm thi hành ──┘
mọi bước ──▶ nhật ký kiểm toán (chuỗi băm) ──▶ báo cáo sự cố tự nháp ──▶ người trực ký trong 10 phút
```

## Lệnh tới phương tiện

B1 không điều khiển phương tiện trực tiếp. Vũ chốt ngày 30/11/2026: lệnh đi song song qua hai kênh, xác nhận tới trước
từ kênh nào thì ghi kênh đó.

1. **Trạm điều khiển của khách (I-07)**, qua chính kênh khách đang gửi telemetry; hợp đồng ở
   [`api/i07-telemetry.openapi.yaml`](../api/i07-telemetry.openapi.yaml).
2. **Thiết bị Network Remote ID gắn trên phương tiện (I-10, chờ duyệt)**. Phụ lục 07 chưa công bố nên B1 dùng giao thức tạm,
   gói trong `b1/netrid`; hợp đồng ở [`api/i10-netrid-device.openapi.yaml`](../api/i10-netrid-device.openapi.yaml).
   Trưởng bộ phận duyệt thiết bị (số sê-ri, UAS ID, cấu hình nhận dạng hoặc giám hộ, khoá công khai EC P-256) qua
   `POST /v1/netrid/devices`. Mỗi yêu cầu của thiết bị có chữ ký của thiết bị (chống giả, gửi lại, sửa thân); mỗi bản tin
   B1 gửi xuống có chữ ký của B1, ghi rõ thiết bị nhận, số thứ tự, hạn 30 giây. Thiết bị nhận lệnh tới khi lệnh đóng, kể cả
   khi trạm của khách đã xác nhận.

| Kênh | Xuống | Xác nhận |
|---|---|---|
| HTTPS | Khách hỏi vòng dài `GET /telemetry/v1/flights/{id}/commands?after=&wait=` | `POST …/commands/{cid}/ack` |
| MQTT 5 | B1 đăng `b1/v1/commands/{flightId}` (QoS 1) cho chuyến đã gửi telemetry qua MQTT | Khách đăng `b1/v1/commands/{flightId}/ack` |
| MAVLink v2 | COMMAND_LONG từ sysid 250, compid 190, ký bằng khoá của chuyến: NAV_LAND 21, NAV_RETURN_TO_LAUNCH 20, DO_PAUSE_CONTINUE 193 | COMMAND_ACK |
| Network Remote ID (I-10) | Thiết bị hỏi vòng dài `GET /netrid/v1/devices/{id}/interventions?after=&wait=` | `POST …/interventions/{cid}/ack` |

- Ba loại lệnh: `HOLD` dừng tại chỗ, `RTL` quay về điểm cất cánh, `LAND` hạ cánh tại chỗ.
- Lệnh HTTPS, MQTT mang chữ ký JWS ES256 của B1 (cùng khoá với cho phép cất cánh, công khai ở `/v1/signing-keys`), nên
  trạm điều khiển kiểm được nguồn gốc và đúng chuyến. Lệnh MAVLink dùng chữ ký MAVLink v2 của chuyến.
- Vòng đời: `issued → sent → acknowledged → executing → completed`; hoặc `rejected` (trạm từ chối, nêu lý do), `failed`
  (hết hạn 10 phút chưa xong), `superseded` (có lệnh mới hơn cho chuyến), `cancelled` (gỡ lệnh dừng).
- B1 gửi lại mỗi giây trên MQTT, MAVLink tới khi có xác nhận. Quá 5 giây chưa xác nhận: cảnh báo nguy cấp
  `COMMAND_UNACKED` ("gọi điện cho người điều khiển"). Quá 30 giây chưa thấy thi hành: `COMMAND_NOT_EXECUTED`.
  Trạm từ chối: `COMMAND_REJECTED`.
- **Xác nhận chưa đủ.** B1 chỉ coi lệnh đang thi hành khi telemetry cho thấy:
  LAND: chế độ LAND, tốc độ thẳng đứng ≤ −0,3 m/s hoặc đã hạ ≥1,5 m; RTL: chế độ RTL hoặc hướng bay lệch ≤45° so với hướng
  về điểm cất cánh; HOLD: chế độ LOITER, POSHOLD, BRAKE, HOLD hoặc tốc độ ≤1 m/s. Xong khi tắt động cơ hoặc cao ≤0,5 m và
  tốc độ ≤0,5 m/s. Bằng chứng (mẫu telemetry) lưu trong lệnh.
- Mỗi lệnh có nhật ký kiểm toán riêng: `control.command.issue`, `control.command.ack` (kênh, kết quả),
  `control.command.completed` hoặc `failed`, `superseded`.
- Chuyến đang có lệnh cùng loại chưa xong thì lệnh dừng mới không lập lệnh trùng (ví dụ nhiệm vụ hai khối, chuyến qua cả hai).

Ngưỡng cấu hình: `B1_COMMAND_ACK_TIMEOUT_S` (5), `B1_COMMAND_EXEC_TIMEOUT_S` (30), `B1_COMMAND_RESEND_S` (1),
`B1_COMMAND_TTL_S` (600).

## Thang dừng 3 cấp (F-07, AT-08)

`POST /v1/stops` `{level, action, reason, flight_id | block_id}`. Quyền `STOP_ISSUE`: Cán bộ an toàn bay trực ban, Trưởng
bộ phận (phải đang trong ca trực), có MFA.

| Cấp | Phạm vi | Phương tiện đang bay nhận lệnh | Chuyến đã cho phép chưa bay |
|---|---|---|---|
| 1 dừng thiết bị | Một chuyến | Chuyến đó | Bị rút cho phép (`suspended`) |
| 2 dừng khối | Một khối | Chuyến có kế hoạch qua khối, cộng chuyến đang ở trong khối dù kế hoạch không qua (đi lệch) | Bị rút cho phép |
| 3 dừng toàn hành lang | Cả hành lang | Mọi chuyến đang bay | Bị rút cho phép |

- Lệnh dừng cấp 2, 3 còn hiệu lực chặn cho phép cất cánh mới trong phạm vi (điều kiện `NOT_STOPPED`).
- Gỡ: `POST /v1/stops/{id}/lift` bắt buộc văn bản xác nhận của Ban công tác liên ngành `{reference, confirmed_by}`. Chuyến bị
  rút cho phép trở về `scheduled`, cho phép cũ bị thu hồi (`revoked_at`), phải cho phép cất cánh lại.
- Chuyến bị rút cho phép vẫn gửi được telemetry; nếu phương tiện bật động cơ thì cảnh báo nguy cấp `TAKEOFF_WHILE_STOPPED`.
- Khách nhận thông báo cho từng chuyến bị ảnh hưởng. Nhật ký: `control.stop.issue`, `control.stop.lift`.

## Nhiệm vụ an ninh – quốc phòng (F-08, AT-02)

`POST /v1/missions` `{request_reference, requesting_agency, block_ids?, starts_at?, ends_at}`. Quyền `MISSION_MANAGE`: chỉ
Trưởng bộ phận, đang trong ca trực. Giả định đang chờ xác nhận: Bộ Quốc phòng, Bộ Công an chỉ xem; Trưởng bộ phận kích hoạt
theo văn bản yêu cầu và ghi số văn bản.

1. Huỷ mọi chuyến `scheduled`, `cleared`, `suspended` trong vùng và khung giờ nhiệm vụ. Yêu cầu bay có khung bị huỷ được quyền
   đặt lại (xếp trước khi trùng khung) tới hết nhiệm vụ + 7 ngày (`B1_MISSION_REBOOK_DAYS`); khách được báo.
2. Lệnh dừng cấp 2 LAND cho từng khối (cấp 3 nếu nhiệm vụ phủ cả hành lang). Nhiệm vụ bắt đầu sau thì vòng định kỳ ra lệnh
   lúc tới giờ. Kích hoạt và vòng định kỳ không bao giờ ra lệnh dừng hai lần cho cùng nhiệm vụ.
3. Kỳ xếp lịch không xếp vào vùng, khung giờ nhiệm vụ (lý do `MISSION_MODE`).
4. Lệnh dừng của nhiệm vụ không gỡ riêng được. `POST /v1/missions/{id}/end` cần văn bản xác nhận, gỡ mọi lệnh dừng của nhiệm vụ.

## Rào địa lý (AT-07)

- **Cảnh báo trước** `GEOFENCE_NEAR` khi còn dưới 200 m (`B1_GEOFENCE_WARN_M`) tới ranh khối đang kích hoạt của chuyến. Ranh
  chung giữa hai khối cùng kích hoạt của chuyến không tính.
- **Vượt ranh** `BOUNDARY` (nguy cấp, có `outside_m`). B1 tự gửi `LAND` (`B1_GEOFENCE_AUTO_ACTION`, để trống để tắt) một lần,
  không gửi lại trong 60 giây; không gửi nếu phương tiện đã tự chuyển LAND/RTL (rào địa lý trên phương tiện) hoặc đã ở dưới đất.
- Trên bản sao số, phương tiện 15 m/s vượt ranh khoảng 32 m; B1 đưa lệnh tới phương tiện trong 0,05–0,15 s sau mẫu vượt ranh.
  Phần lớn quãng vượt là quãng hãm v²/2a: với giả định hãm 4 m/s², 50 m chỉ giữ được khi tốc độ sát ranh khoảng ≤18 m/s
  (lần thử 25 m/s vượt khoảng 85 m). Nếu hành lang cho bay nhanh hơn, cần ra lệnh sớm theo thời gian còn tới ranh và quãng
  hãm, hoặc giới hạn tốc độ gần ranh trong phương án an toàn bay.

## Báo cáo sự cố (F-09)

- Tự nháp ngay khi có: lệnh dừng, nhiệm vụ, vượt rào địa lý, lệnh quá hạn xác nhận hoặc thi hành. Bản nháp gồm dòng thời gian
  (lệnh, xác nhận, thi hành, cảnh báo), vị trí, giới hạn đo (độ chính xác vị trí, trễ telemetry), chuyến liên quan.
- Hạn ký: 10 phút từ lúc xảy ra (`B1_INCIDENT_SIGN_DUE_S`). Còn 2 phút: cảnh báo `INCIDENT_REPORT_DUE`; quá hạn: nguy cấp.
- Ký: `POST /v1/incidents/{id}/sign` với tường thuật; người trực có MFA và đăng nhập lại trong 10 phút. Bản ghi được băm
  SHA-256 và ký JWS ES256; sau khi ký không sửa được.
- Cơ quan quản lý đọc được (`FLIGHT_READ_ALL`); khách không đọc được. Người trực ghi sự cố thủ công bằng `POST /v1/incidents`.

## Kiểm thử

- `tests/test_stop_ladder.py`, `tests/test_missions_geofence_incidents.py`: tự động, mỗi lần chạy CI.
- `tools/at_step5_twin.py` + `twin/vehicle.py`: AT-08, AT-07, AT-02 trên bản sao số với phương tiện có động học, nối qua cả ba
  kênh, đo từ phía phương tiện. Giả định động học (hãm 4 m/s², hạ 1,5 m/s, trạm phản ứng 0,3 s) ghi trong biên bản.
- `tests/test_netrid.py`, `tools/at_i10_twin.py` + `twin/netrid.py`: kênh qua thiết bị Network Remote ID. Trên bản sao số:
  kênh lệnh của khách hỏng mà lệnh vẫn tới phương tiện qua thiết bị; hai kênh cùng chạy, phương tiện thi hành một lần; thiết
  bị từ chối bản tin gửi lại, của thiết bị khác, khoá lạ, quá hạn. Biên bản ở `docs/acceptance/i10.md`.

## Màn hình vận hành `/ops/live`

Dưới bảng chuyến đang bay có bốn thẻ, làm mới mỗi 2 giây và ngay khi có cảnh báo về lệnh, vượt ranh hoặc sự cố:

- **Thang dừng:** nút “Dừng” trên từng chuyến (cấp 1), chọn khối rồi “Dừng khối” (cấp 2), “Dừng toàn hành lang” (cấp 3).
  Mọi lệnh qua một bảng xác nhận ngay trên trang: phạm vi, hành động (hạ cánh, quay về, dừng tại chỗ), lý do bắt buộc.
  Lệnh dừng đang hiệu lực có nút “Gỡ dừng…” với số văn bản và người xác nhận; lệnh của nhiệm vụ không có nút gỡ.
- **Lệnh tới phương tiện:** 12 lệnh gần nhất, trạng thái, kênh xác nhận, thời gian xác nhận và bắt đầu thi hành.
- **Nhiệm vụ:** Trưởng bộ phận kích hoạt (số văn bản, cơ quan yêu cầu, khối, giờ kết thúc) và kết thúc có xác nhận.
- **Báo cáo sự cố:** đếm ngược hạn ký 10 phút, ký với tường thuật và ô xác nhận.

Chỉ người có quyền thấy nút. Thử trên bản sao số: `python tools/at_step5_ui.py` (7 bước, ảnh ở `docs/img/ops-*.png`).
