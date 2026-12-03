# Hồ sơ chuyến bay, phát lại, báo cáo, quản lý dữ liệu, tài khoản chỉ đọc (bước 6)

Đặc tả B1 v0.1, Mục 4.6, 7.2, F-10, F-11: gói hồ sơ niêm phong SHA-256, phát lại ≥10 Hz, báo cáo kết quả bay thử,
nhóm dữ liệu, thời hạn lưu, làm mờ, trích xuất có kiểm soát quyền.

## Gói hồ sơ chuyến bay (lớp L8)

Dịch vụ `b1/records`, schema `records`. Mỗi chuyến có một hoặc nhiều phiên bản gói; mỗi phiên bản là một tệp ZIP ở kho ghi
một lần (`B1_RECORDS_STORE=file`, thư mục `B1_RECORDS_DIR`), cộng một dòng trong `records.flight_record` giữ mã băm SHA-256 của
tệp, danh mục và chữ ký JWS ES256 của B1 trên (mã gói, chuyến, phiên bản, sha256). Trigger chặn sửa dòng; muốn lập lại thì
thêm phiên bản.

- **Tự lập:** khi chuyến ở trạng thái `landed` và không có mẫu mới trong `B1_RECORDS_SETTLE_S` giây (mặc định 60, để kịp
  nhận mẫu gửi bù). Cán bộ (Trưởng bộ phận, Cán bộ an toàn bay trực ban, Kỹ thuật viên bay thử) lập thêm phiên bản bằng
  `POST /v1/flights/{id}/records`.
- **Đọc:** `GET /v1/flights/{id}/records`, `GET /v1/records/{rid}`, `GET /v1/records/{rid}/download?purpose=` (ZIP gốc, cần
  quyền đọc dữ liệu cá nhân và mục đích; B1 băm lại trước khi trả, kho bị sửa thì trả 409; mỗi lần tải ghi nhật ký kèm mục đích),
  `GET /v1/records/{rid}/export` (xem Quản lý dữ liệu), `GET /v1/records/{rid}/verify` (mã băm, chữ ký, từng tệp).
- **Thay kho:** dịch vụ chỉ dùng `put`, `get`, `exists` của `RecordStore` (`b1/records/storage.py`). Có hai kho, chọn bằng
  `B1_RECORDS_STORE`: `file` (thư mục ghi một lần) và `pg` (bảng `records.object_blob` chỉ ghi thêm, đi cùng sao lưu
  PostgreSQL). Kho đối tượng có khoá WORM sẽ là kho thứ ba khi chốt D2. Đã chạy AT-13: `docs/acceptance/step8-at13.md`.

| Tệp | Nội dung | Nhóm dữ liệu |
|---|---|---|
| `manifest.json` | Định dạng `b1.flight-record/0.1`, chuyến, khoảng dữ liệu, số lượng, danh sách tệp kèm SHA-256, nguồn, giới hạn phép đo, phần chưa có | |
| `flight.json` | Chuyến, bản ghi cho phép cất cánh có chữ ký | kỹ thuật |
| `telemetry.csv`, `telemetry.parquet` | Mọi mẫu telemetry của chuyến, đủ ba nhãn thời gian | kỹ thuật |
| `track.geojson`, `track.kml` | Quỹ đạo (độ cao so với mực nước biển nếu có), điểm cất cánh, điểm cảnh báo và lệnh | kỹ thuật |
| `events.json` | Cảnh báo, lệnh tới phương tiện, lệnh dừng, báo cáo sự cố liên quan | an ninh |
| `surveillance.json` | Remote ID của UAS ID thu tại trạm, thời tiết, trạng thái trạm (±5 phút quanh chuyến), kết quả đối chiếu | kỹ thuật |
| `audit.json` | Nhật ký kiểm toán của chuyến, lệnh, lệnh dừng, sự cố, kèm mã băm chuỗi | cá nhân |
| `summary.pdf` | Trang tóm tắt, giới hạn phép đo, bảng mã băm | kỹ thuật |

Nhóm dữ liệu (cá nhân, kỹ thuật, an ninh, Mục 7.2) ghi cho từng tệp để bước quản lý dữ liệu áp thời hạn lưu và quyền.

**Chưa có:** video MP4/H.265 có mã thời gian (chưa có nguồn camera trạm); PDF chưa đạt PDF/A-3. Phông chữ có dấu cho PDF:
DejaVu Sans (`fonts-dejavu-core` trong Dockerfile).

## Phát lại (F-10, AT-11)

Phát lại đọc đúng một phiên bản gói (`GET /v1/records/{rid}/replay`, hoặc `GET /v1/flights/{id}/replay` cho phiên bản mới
nhất): B1 lấy tệp ZIP từ kho, kiểm mã băm, đọc `telemetry.parquet`, `events.json`, `surveillance.json` và trả dữ liệu dạng cột:

- Telemetry lấy mẫu lại đều 10 Hz (`series`, khung thứ i ở `t0` + i/10 giây): vị trí, độ cao so với mặt đất và mực nước biển,
  tốc độ ngang, đứng, hướng (nội suy vòng tròn), pin, HDOP, chỉ tiêu đường truyền điều khiển (trạng thái, RSSI, chất lượng),
  chế độ, động cơ. Số đo nội suy tuyến tính; chế độ, trạng thái giữ giá trị gần nhất trước đó.
- `gap`: khung nằm trong khoảng > 2 giây không có mẫu; giao diện tô xám và ghi "khoảng trống", không vẽ như có dữ liệu thật.
- Sự kiện trên cùng trục (`t_ms` từ `t0`): cảnh báo, các mốc của lệnh tới phương tiện (lập, xác nhận, bắt đầu thi hành, xong),
  lệnh dừng, sự cố; thời tiết và Remote ID thu tại trạm.
- `open_ms`: thời gian B1 mở gói và dựng dữ liệu. B1 giữ 8 gói gần nhất trong bộ nhớ. Trả nén gzip khi trình duyệt chấp nhận.

Màn hình `/ops/replay`: chọn chuyến (gói mới nhất của mỗi chuyến), bản đồ hành lang với quỹ đạo và điểm sự kiện, phát hoặc dừng,
tốc độ 0,1× đến 10×, thanh thời gian, số đọc tại khung hiện tại, biểu đồ độ cao, tốc độ, đường truyền có vạch sự kiện và vùng mất
dữ liệu, danh sách sự kiện bấm để nhảy tới, thời tiết tại trạm, giới hạn phép đo. Ghi rõ đang đọc gói nào, mã băm, thời gian mở.

Chưa có: video (chưa có nguồn camera).

## Báo cáo kết quả bay thử (F-10)

Bảng `records.test_report`; mỗi báo cáo dựa trên đúng một phiên bản gói (`record_id`, `record_sha256`), nên phát lại từ báo cáo
(`/ops/replay?record=…`) đọc đúng gói báo cáo đã dùng.

- **Nháp tự động:** ngay khi có gói đầu tiên của chuyến (B1 tự lập sau hạ cánh), B1 lập nháp phiên bản 1. Mục 4.6 đòi ≤1 giờ;
  trên bản sao số là khoảng 20 giây (60 giây chờ mẫu gửi bù mặc định cộng thời gian lập gói).
- **11 nhóm nội dung** (đặc tả chưa liệt kê; đây là đề xuất, chờ duyệt): 1 thông tin chung; 2 mục tiêu và phạm vi; 3 vùng trời và
  cho phép cất cánh; 4 diễn biến chuyến bay (cất, hạ cánh, thời gian bay, quãng đường, cao nhất, tốc độ); 5 bám tuyến (lệch tim
  tuyến lớn nhất, p95, % thời gian trong vùng bình thường, dự phòng, ngoài); 6 đường truyền điều khiển (chất lượng, RSSI, thời gian
  suy giảm, mất); 7 năng lượng, cờ an toàn; 8 chất lượng dữ liệu (tần suất, khoảng mất, gửi bù, trễ nhận); 9 nhận dạng và giám sát
  (Remote ID thu tại trạm, đối chiếu); 10 sự kiện, cảnh báo, lệnh, sự cố; 11 giới hạn phép đo (bắt buộc) và kết luận.
- Số liệu do B1 tính từ gói, không sửa được. Kỹ thuật viên bay thử, Trưởng bộ phận viết mục tiêu, kết luận, ghi chú từng nhóm
  (`PATCH /v1/reports/{id}`).
- **Ký:** Trưởng bộ phận, xác thực đa yếu tố, phải có mục tiêu và kết luận (`POST /v1/reports/{id}/sign`). B1 dựng PDF, lưu kho ghi
  một lần, ký JWS trên mã báo cáo, chuyến, phiên bản, mã băm gói, mã băm PDF, mã băm nội dung. Đã ký thì trigger chặn sửa; đính
  chính bằng phiên bản mới (`POST /v1/flights/{id}/reports`).
- **Hạn ký:** `B1_REPORT_DUE_WORKING_DAYS` ngày làm việc từ lúc hạ cánh (3 năm thứ nhất, đổi 2 từ năm thứ hai; thứ Bảy, Chủ nhật
  không tính, chưa trừ ngày lễ). Còn dưới 1 ngày: cảnh báo `TEST_REPORT_DUE`; quá hạn: nguy cấp.
- Màn hình `/ops/reports`: danh sách, xem 11 nhóm, viết, lưu nháp, ký có xác nhận đã đọc, tải PDF.

Giả định chờ duyệt: danh sách 11 nhóm; kỹ thuật viên bay thử và Trưởng bộ phận viết, Trưởng bộ phận ký; PDF chưa đạt PDF/A-3.

## Báo cáo tháng, báo cáo đột xuất (F-09)

Mã `b1/records/period.py`. Báo cáo sự cố 5–10 phút đã có ở bước 5 (`docs/stop-ladder-and-incidents.md`).

- **Báo cáo tháng** `BCT-YYYY-MM`: kỳ là một tháng theo giờ Việt Nam. Ngày đầu tháng, vòng kiểm định kỳ tự lập nháp cho tháng
  trước. Lập lại cùng tháng khi còn nháp thì chỉ tính lại số liệu; đã ký thì không lập lại.
- **Báo cáo đột xuất** `BCDX-YYYYMMDD-xxxx`: kỳ tuỳ chọn, tối đa 366 ngày; bắt buộc ghi ai yêu cầu và vì sao.
- **Số liệu:** mỗi dịch vụ tự tính trên bảng của mình qua `period_stats(since, until)`; dịch vụ báo cáo không đọc thẳng bảng
  của dịch vụ khác (AT-13). Có 8 nhóm:
  1. chuyến bay và cho phép cất cánh;
  2. yêu cầu bay, lần chặn theo quy tắc;
  3. kích hoạt khối;
  4. cảnh báo theo loại, mức và thời gian tới khi xác nhận;
  5. lệnh dừng theo cấp, lệnh tới phương tiện, nhiệm vụ an ninh – quốc phòng;
  6. sự cố, số báo cáo gửi đúng hạn;
  7. báo cáo kết quả bay thử;
  8. nhật ký truy vết: số bản ghi, lần bị từ chối, chuỗi mã băm và mã băm đầu chuỗi.

  Một nhóm lỗi thì ghi lỗi trong nhóm đó, các nhóm khác vẫn có.
- **Viết, ký:** Kỹ thuật viên bay thử hoặc Trưởng bộ phận viết tóm tắt và ghi chú từng nhóm (`REPORT_EDIT`). Trưởng bộ phận ký
  (`REPORT_SIGN`, xác thực đa yếu tố). Khi ký, B1 tính lại số liệu, dựng PDF, lưu kho ghi một lần, ký JWS gồm mã băm PDF, mã băm
  nội dung và mã băm đầu chuỗi nhật ký. Đã ký thì trigger chặn sửa, xoá.
- **Mốc nhật ký:** PDF in số bản ghi và mã băm đầu chuỗi lúc ký. Gửi báo cáo tháng ra ngoài B1 tức là công bố mốc. Ai giữ bản
  PDF đều kiểm được nhật ký sau này chưa bị ghi lại (xem `docs/acceptance/step8-at10.md` khi PR AT-10 vào).
- **API:**
  - `POST /v1/period-reports` `{kind: monthly, month}` hoặc `{kind: ad_hoc, start, end, reason}`;
  - `GET /v1/period-reports`, `GET /v1/period-reports/{id}`;
  - `PATCH /v1/period-reports/{id}` `{summary, notes}`;
  - `POST /v1/period-reports/{id}/refresh`;
  - `POST /v1/period-reports/{id}/sign` `{confirm: true}`;
  - `GET /v1/period-reports/{id}/pdf`.

  Tài khoản chỉ đọc (cơ quan quản lý, kiểm toán) xem và tải PDF được.
- **Chưa có:** chỉ tiêu Mục 10.6 của Đề án Hành lang (F-13, phiên bản 2); mẫu trình bày theo văn bản hành chính khi có mẫu của
  tỉnh; thời hạn lưu báo cáo theo kỳ trong danh mục dữ liệu (F-11).

## Quản lý dữ liệu (F-11, Mục 7.2)

Dịch vụ `b1/datagov`. Không có bảng riêng: đọc và xoá qua API Python của từng dịch vụ sở hữu kho (AT-13).

- **Danh mục:** `GET /v1/data/catalog`: 3 nhóm (cá nhân, kỹ thuật, an ninh), kho thuộc nhóm nào, dịch vụ sở hữu, xử lý khi
  hết hạn, các trường cá nhân, mục đích trích xuất (`b1/datagov/catalog.py`).
- **Thời hạn lưu:** `B1_RETENTION_DAYS_PERSONAL|TECHNICAL|SECURITY` (số ngày). Để trống là chưa chốt (UBND tỉnh quyết): B1 không
  xoá gì của nhóm đó. `GET /v1/data/retention`: số bản ghi, bản ghi cũ nhất, số đến hạn từng kho. `POST /v1/data/retention/run`
  (`dry_run` mặc định true; Kỹ sư công nghệ thông tin, Trưởng bộ phận, xác thực đa yếu tố); `B1_RETENTION_AUTO=true` để B1 tự
  chạy mỗi `B1_RETENTION_INTERVAL_S` giây. Mỗi lần chạy ghi nhật ký `datagov.retention.run` với số bản ghi từng kho.

| Kho | Nhóm | Khi hết hạn |
|---|---|---|
| `telemetry.sample` | kỹ thuật | Xoá, chỉ của chuyến có gói hồ sơ kiểm được mã băm trong kho; chuyến chưa có gói thì giữ |
| `telemetry.rejected`, `surveillance.record` | kỹ thuật | Xoá |
| `monitoring.event`, `monitoring.alert` | an ninh | Xoá sự kiện; xoá cảnh báo đã giải toả |
| `records.flight_record`, `records.test_report` | an ninh | Không tự xoá; báo số đến hạn để người có thẩm quyền quyết |
| `audit.audit_log` | cá nhân | Không xoá trước 5 năm (F-12), chỉ ghi thêm; B1 chưa xoá nhật ký |
| `registry.*`, `identity.user_account` | cá nhân | Chưa tự xoá: theo hồ sơ khách hàng, vòng đời tài khoản (thiết kế chi tiết) |

- **Trích xuất:** `GET /v1/records/{rid}/export?purpose=&profile=auto|full|redacted`. Mục đích bắt buộc, trong danh mục. `auto`:
  người có quyền đọc dữ liệu cá nhân (Trưởng bộ phận, Kiểm toán) nhận bản đầy đủ, người khác nhận bản làm mờ; đòi bản đầy đủ khi
  không có quyền thì 403 và ghi nhật ký. Bản trích xuất là ZIP dẫn xuất định dạng `b1.flight-record-export/0.1`: manifest ghi
  `derived_from` (mã, SHA-256, chữ ký gói gốc), mục đích, người trích xuất, cách làm mờ, mã băm từng tệp và tệp nào trùng gói
  gốc. Header `X-Export-SHA256`, `X-Export-Signature` (JWS của B1 trên mã băm bản trích xuất và gói gốc). Gói gốc không đổi.
- **Làm mờ:** các trường cá nhân (người thao tác, người ký, người lập, mã người điều khiển, mã khách hàng…) thay bằng bí danh
  `ẩn-xxxxxxxx` (HMAC-SHA256 theo khoá B1 và mã lần trích xuất): trong một bản cùng người cùng bí danh, giữa hai bản không nối
  được. Bỏ hẳn vị trí người điều khiển, địa chỉ IP, phần tường thuật. Vai trò giữ lại. Tác nhân hệ thống (`system:…`) giữ nguyên.
  Telemetry, quỹ đạo không có trường cá nhân nên giữ nguyên. `summary.pdf` dựng lại từ danh mục đã làm mờ.

Giả định chờ duyệt: thời hạn lưu từng nhóm (chờ UBND tỉnh); ai có quyền đọc dữ liệu cá nhân, ai áp thời hạn lưu; "làm mờ" là
che trường cá nhân khi trích xuất, làm mờ hình ảnh làm khi có dữ liệu camera.

## Tài khoản và API chỉ đọc (I-03, AT-12)

Mục 6: "API chỉ đọc cho tỉnh và cơ quan quản lý, có từ bản 1: vị trí, vận tốc, quỹ đạo dự kiến, trạng thái khối, danh sách chuyến
đã xếp lịch". Dịch vụ `b1/oversight`, chỉ có GET, đọc qua API Python của giám sát, vùng trời, vận hành. Quyền `oversight.read`:
Bộ Quốc phòng, Bộ Công an, Ban công tác liên ngành (vai trò `regulator`), Bộ phận điều phối bay tầm thấp, Kiểm toán, tài khoản máy
của cổng tỉnh và cán bộ hành lang. Tài khoản máy dùng OAuth 2.0 giữa máy chủ như các giao diện khác.

| Đường dẫn | Nội dung |
|---|---|
| `GET /oversight/v1/snapshot` | Chuyến đã cho phép cất cánh, đang bay: vị trí (độ cao kèm hệ quy chiếu, tuổi dữ liệu), vận tốc, trạng thái phù hợp hành lang, quỹ đạo dự kiến (khung giờ, khối được phép kèm tầng độ cao, điểm dự đoán 10/30/60 giây); trạng thái từng khối |
| `GET /oversight/v1/snapshot.geojson` | Như trên, GeoJSON: khối, chuyến (Point có độ cao), quỹ đạo dự đoán 60 giây |
| `GET /oversight/v1/blocks` | Trạng thái khối, đợt kích hoạt hiện tại và sắp tới |
| `GET /oversight/v1/flights?from=&to=` | Chuyến đã xếp lịch, đã cho phép, đang bay, đã hạ cánh trong khoảng (mặc định 7 ngày, tối đa 31) |

Không có dữ liệu cá nhân trong I-03 (khách hàng chỉ ghi mã). Quỹ đạo dự kiến hiện là ngoại suy tuyến tính theo hướng, tốc độ;
kế hoạch theo điểm của khách chưa có trong hợp đồng I-07. Bàn giao gói cho tỉnh: `GET /v1/records/{rid}/export?purpose=province_handover`.

Màn hình vận hành (`/ops/`, `/ops/live`, `/ops/replay`, `/ops/reports`) mở được với tài khoản chỉ đọc và ẩn mọi nút thao tác.
`tests/test_readonly.py` thử mọi thao tác ghi (POST, PUT, PATCH, DELETE) của B1 bằng tài khoản cơ quan quản lý, Kiểm toán, Bộ phận
điều phối bay tầm thấp: đều bị từ chối; vai trò cơ quan quản lý, Kiểm toán không được cấp quyền ghi nào.

Giả định chờ duyệt: danh sách vai trò đọc I-03; phạm vi dữ liệu chia sẻ với Bộ Quốc phòng, Bộ Công an (Mục 9) có thể thu hẹp.

## Kiểm thử

- `tests/test_records.py`: nội dung và mã băm từng tệp, đọc được CSV, Parquet, GeoJSON, KML, PDF; phiên bản tăng; quyền;
  sửa dòng bị chặn; sửa tệp trong kho bị phát hiện; kho không ghi đè; tự lập sau hạ cánh, không lập trùng; phát lại 10 Hz
  đúng số khung, đánh dấu khoảng mất dữ liệu, quyền.
- `tests/test_reports.py`: cộng ngày làm việc; nháp tự lập từ gói, đủ 11 nhóm; quyền viết, ký; ký thiếu kết luận bị chặn; PDF đúng
  mã băm, chữ ký kiểm được; đã ký không sửa được (API và trigger); phiên bản mới; cảnh báo quá hạn.
- `tests/test_datagov.py`: bí danh nhất quán trong một bản, khác giữa hai bản; trích xuất làm mờ, đầy đủ theo quyền, mục đích
  bắt buộc, chữ ký, nhật ký kể cả lần bị từ chối; chưa chốt hạn thì không xoá; hết hạn chỉ xoá telemetry của chuyến đã có gói,
  gói vẫn kiểm được và phát lại được; quyền chạy.
- `tests/test_readonly.py`: AT-12 (như trên) và I-03: vị trí, vận tốc, quỹ đạo dự kiến, khối, GeoJSON, lịch; cổng tỉnh đọc được,
  khách hàng không.
- `tools/at_step6_twin.py` + `tools/at_step6_ui.js`: chuyến 30 phút 10 Hz trên bản sao số, đo thời gian lập gói, mở phát lại
  qua API và trình duyệt, thử các nút trên màn hình; nháp báo cáo, Trưởng bộ phận viết và ký trên màn hình
  (`tools/at_step6_report_ui.js`); trích xuất làm mờ, đầy đủ; I-03 khi đang bay; thử mọi thao tác ghi trong hợp đồng OpenAPI
  bằng tài khoản chỉ đọc; màn hình với tài khoản cơ quan quản lý (`tools/at_step6_readonly_ui.js`). Biên bản
  `docs/acceptance/step6.md`.
