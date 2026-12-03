# Đối chiếu phiên bản đầu tiên

Mục 10.2 dừng ở bước 7. Đích tiếp theo là **định nghĩa xong phiên bản đầu tiên** [đề xuất]:

- F-01 đến F-12 chạy;
- AT-01 đến AT-13 qua;
- USS và DSS qua bộ kiểm thử tuân thủ;
- có biên bản đánh giá an ninh thông tin.

Bảng dưới đối chiếu trạng thái sau bước 8f ngày 2026-12-03. "Bản sao số" là chạy trên môi trường thử, chưa phải hiện trường.

**Biên bản nghiệm thu phiên bản đầu tiên: [acceptance/v1/README.md](acceptance/v1/README.md)**: AT-01 đến AT-13 qua cùng một lượt trên bản sao số mới, mỗi bài một CSDL mới.

## 1. Chức năng F-01 đến F-12

| Mã | Chức năng | Trạng thái | Bằng chứng | Còn thiếu |
|---|---|---|---|---|
| F-01 | Tiếp nhận đăng ký | Chạy | `b1/registry`, `b1/gateway` (I-01), `b1/connectors/i02.py`; AT-01 | I-02 chưa có API thật, đang dùng mô-đun giả lập hoặc đối chiếu tay |
| F-02 | Xếp lịch bay | Chạy | `b1/scheduling` (ưu tiên, xung đột, khối, hạn 3 ngày làm việc); dự báo "không bay" chỉ cảnh báo (bước 8c, Vu chốt) | — |
| F-03 | Quản lý khối vùng trời | Chạy | `b1/airspace`; AT-03 (p95 208 ms) | Ý định bay F3548 qua DSS cho khối đã kích hoạt (xem Mục 3) |
| F-04 | Cho phép cất cánh | Chạy | `b1/operations`; AT-04; rủi ro thời tiết "được bay / thận trọng / không bay" theo đoạn tuyến và lớp độ cao (bước 8c, `telemetry-and-monitoring.md`); điều kiện `USS_INTENT` khi bật USS | — |
| F-05 | Giám sát thời gian thực | Chạy | `b1/telemetry`, `b1/surveillance`, `/ops/live`, `b1/rid` (Network Remote ID F3411 qua DSS, bước 8e) | Bước 4 đo luồng trực tiếp 4,68 Hz (cần ≥5 Hz): đã sửa ở bước 8a |
| F-06 | Cảnh báo, giám sát tuân thủ | Chạy | `b1/monitoring`; alert p95 252 ms trên bản sao số; AT-07 | — |
| F-07 | Thang dừng 3 cấp | Chạy | `b1/control`; AT-08 (bước 8f sửa lỗi lệnh đè lệnh, xem biên bản v1) | — |
| F-08 | Nhiệm vụ an ninh – quốc phòng | Chạy | AT-02 | — |
| F-09 | Báo cáo | Chạy | Báo cáo sự cố (`b1/incidents`), báo cáo kết quả bay thử (`b1/records/reports.py`), báo cáo tháng và đột xuất (`b1/records/period.py`, bước 8c) | — |
| F-10 | Bằng chứng, phát lại | Chạy | AT-11 | — |
| F-11 | Quản lý dữ liệu | Chạy | `b1/datagov`; AT-11 | Thời hạn lưu từng nhóm chờ UBND tỉnh chốt |
| F-12 | Quản trị người dùng | Chạy | `b1/identity`, `b1/auth.py` (MFA theo `amr`), `b1/audit` (chuỗi mã băm, giữ ≥5 năm); AT-10 | — |

## 2. Bài nghiệm thu AT-01 đến AT-13

Lượt chạy lại toàn bộ ở bước 8f: [acceptance/v1/README.md](acceptance/v1/README.md). Cột "Lần đầu" là biên bản của bước làm ra bài.

| Mã | Trạng thái (bước 8f) | Lần đầu | Còn thiếu |
|---|---|---|---|
| AT-01 | Qua trên bản sao số: 9/9 ca bị chặn, có nhật ký | `acceptance/step2-at01-at04.md` | — |
| AT-02 | Qua trên bản sao số | `acceptance/step5.md` | — |
| AT-03 | Qua trên bản sao số: p95 306 ms | `acceptance/step3-at03.md` | — |
| AT-04 | Qua trên bản sao số | `acceptance/step2-at01-at04.md` | — |
| AT-05 | Qua trên bản sao số, qua USS của B1: 1.823/1.823 giây (100%), đối chiếu 100%, độ trễ p95 0,37 s | `acceptance/step8-at05.md` | Chạy trên hạ tầng thật có TLS |
| AT-06 | Qua trên bản sao số: p95 283 ms | `acceptance/step4.md`; ước tính hiện trường ở `acceptance/step7-field-estimate.md` | Tiêu chí ghi "đo tại hiện trường": chờ đội hiện trường. CT-7 chạy kèm trượt sát ngưỡng dưới tải (98,7% so với 99%), cần đo lại chi phí nhận mẫu |
| AT-07 | Qua trên bản sao số: vượt ranh tối đa 32,4 m | `acceptance/step5.md` | — |
| AT-08 | Qua trên bản sao số | `acceptance/step5.md` | — |
| AT-09 | Qua trên bản sao số | `acceptance/step7.md`, diễn tập thực địa | Số đo thật tại trạm RIS |
| AT-10 | Qua trên bản sao số, trừ biên bản: MFA 53/53 lần gọi đặc quyền, 12/12 vai trò khi bắt buộc MFA; nhật ký không sửa được | `acceptance/step8-at10.md` | Biên bản của đơn vị đánh giá độc lập |
| AT-11 | Qua trên bản sao số: mở phát lại chuyến 30 phút 0,63 s | `acceptance/step6.md` | — |
| AT-12 | Qua trên bản sao số | `acceptance/step6.md` | — |
| AT-13 | Qua trên bản sao số: 0 tệp lớp quy tắc đổi khi thay kho gói hồ sơ và mô-đun I-02 | `acceptance/step8-at13.md` | — |

## 3. USS và DSS qua bộ kiểm thử tuân thủ

- **DSS:** InterUSS DSS trên YugabyteDB qua bộ kiểm thử F3548 và F3411 ở bước 1. Các lỗi còn lại đều do môi trường thử cục bộ.
- **USS hành lang (F3548):** B1 tự làm USS (D1, Vu chốt 2026-12-03), qua `uss_qualifier` F3548: 33/35 yêu cầu đạt, 0 trượt
  (`acceptance/step8-uss-f3548.md`, bước 8d).
- **Network Remote ID (F3411-22a):** B1 là bên cung cấp Remote ID, qua `uss_qualifier` F3411-22a: 30/34 yêu cầu bắt buộc của bên
  cung cấp đạt, 3 bộ kiểm thử chưa tự kiểm; chỉ NET0220 (dùng https) trượt do môi trường thử chạy http (`acceptance/step8-netrid-f3411.md`, bước 8e).
- Còn lại: chạy với DSS, máy chủ cấp quyền và tên miền thật có TLS; máy chủ cấp quyền phải cấp cho B1 các phạm vi
  `utm.strategic_coordination`, `utm.conformance_monitoring_sa`, `rid.service_provider`, `rid.display_provider`.

## 4. Thứ tự đề xuất

| Việc | Nội dung | Phụ thuộc |
|---|---|---|
| 8a | Bảng này; sửa luồng trực tiếp ≥5 Hz (xong) | — |
| 8b | Nghiệm thu AT-10 và AT-13 trên bản sao số (xong) | — |
| 8c | Báo cáo tháng, báo cáo đột xuất (F-09); đánh giá thời tiết "được bay / thận trọng / không bay" cho xếp lịch và cho phép cất cánh (F-02, F-04) (xong) | — |
| 8d | USS hành lang F3548: ý định bay qua DSS, API USS cho USS khác; chạy `uss_qualifier` (xong, PR #34) | D1 |
| 8e | Network Remote ID F3411 qua USS của B1; chạy lại AT-05 toàn tuyến (xong) | D1, 8d |
| 8f | Chạy lại toàn bộ AT-01..AT-13 trên một bản sao số mới, lập biên bản phiên bản đầu tiên (xong, `acceptance/v1/README.md`) | 8b–8e |

Việc không do đội phần mềm làm: biên bản đánh giá an ninh của đơn vị độc lập (AT-10), số đo tại hiện trường (AT-06, AT-09),
thời hạn lưu dữ liệu (F-11), API I-02 của Bộ Công an.

Việc tiếp theo của đội phần mềm: đo chi phí nhận mẫu dưới tải gửi bù (CT-7, xem Mục 5 của biên bản v1); hạ tầng thật có TLS
cho B1, DSS, máy chủ cấp quyền.
