# Nghiệm thu bước 8d: USS của B1 qua bộ kiểm thử F3548 của InterUSS

Ngày chạy: 2026-12-03, bản B1 `0.2.0-dev` (nhánh `claude/step8d-uss-dss`).
Bộ kiểm thử: `uss_qualifier` của interuss/monitoring, commit `4dc36dd` (bản 0.38.0), bộ `suites.astm.utm.f3548_21`.

## Môi trường

Môi trường thử cục bộ của InterUSS (`build/dev/run_locally.sh`): 2 DSS InterUSS (YugabyteDB), dummy-oauth, mock_uss.
Cấu hình `tools/uss_qualifier/b1_f3548.yaml` lấy từ `configurations/dev/f3548_self_contained.yaml`, thay `uss2` (mock_uss) bằng
B1: hai bên lập kế hoạch bay là `uss1` (mock_uss, bên đối chứng) và `b1` (bên được kiểm thử). B1 chạy trong container
`scdsc.b1.localutm`, bật USS và giao diện kiểm thử `flight_planning/v1`, token hệ sinh thái do dummy-oauth cấp.

Chạy lại: `TEST_CERTS=<monitoring>/build/test-certs tools/uss_qualifier/run.sh`.

## Kết quả

uss_qualifier hoàn thành, báo cáo **đạt kiểm tra hợp lệ** (exit 0), 69 lượt kịch bản trong khoảng 1,5 phút. Không có kiểm tra nào
trượt với B1. Các kiểm tra trượt còn lại đều là "DSS không có địa chỉ công khai" của hai DSS cục bộ, nằm trong danh sách được
chấp nhận của cấu hình gốc.

Yêu cầu ở báo cáo `gate3` cho B1 (bộ `scd_no_dss`): **33 đạt, 0 trượt, 2 chưa kiểm**.

| Yêu cầu | Kết quả |
|---|---|
| GEN0100, GEN0105, GEN0300, GEN0305, GEN0310, GEN0500 | Đạt |
| OPIN0015, OPIN0020, OPIN0025, OPIN0030, OPIN0040 | Đạt |
| SCD0035, SCD0040, SCD0045, SCD0050, SCD0075, SCD0080, SCD0085, SCD0090, SCD0095 | Đạt |
| USS0005, USS0105 (1, 3, 4) | Đạt |
| interuss flight_planning: ClearArea, DeleteFlightSuccess, ExpectedBehavior, ImplementAPI, Readiness; RunToCompletion; NoDssEntityNoNotification | Đạt |
| OPIN0035 | Chưa kiểm: kiểm ở kịch bản quyền truy cập DSS, chỉ áp dụng cho bên có DSS (uss1 đạt) |
| FlightCoveredByOperationalIntent | Chưa kiểm: chỉ phát sinh khi chuyến đang bay mất ý định; mock_uss cũng chưa kiểm |

Trạng thái tổng của báo cáo là `NotFullyVerified` cho cả `b1` và `uss1` (mock_uss của InterUSS) vì còn yêu cầu chưa kiểm ở
trên, không phải vì trượt.

## Lỗi tìm ra khi chạy và đã sửa

| Kịch bản | Lỗi của B1 | Sửa |
|---|---|---|
| Validation of operational intents | Trả `uss_availability: Normal`, DSS ghi `Unknown` (USS0005) | Lấy theo DSS |
| Conflict with higher priority | Cho sửa ý định đã lên kế hoạch thành xung đột với ưu tiên cao hơn có từ trước (SCD0020) | Xung đột với ưu tiên cao hơn luôn chặn, trừ khi đang bay sửa tiếp (SCD0030) |
| Equal priority not permitted | DSS từ chối chuyển sang Nonconforming: thiếu phạm vi `utm.conformance_monitoring_sa` | Xin thêm phạm vi khi vào hoặc ra Nonconforming/Contingent; **máy chủ cấp quyền thật phải cấp phạm vi này cho B1** |
| Data validation of GET | Chấp nhận chi tiết sai kiểu (`state: Flying`, `priority: 1.2`) và vẫn lập kế hoạch (SCD0035) | Kiểm chi tiết theo utm.yaml; không lấy được chi tiết hợp lệ thì không lập kế hoạch |
| Down USS | Không lập kế hoạch được khi USS kia Down và không trả lời (SCD0005) | Ý định Accepted của USS Down coi như ưu tiên thấp nhất, đang bay coi như cao nhất |
| Aggregate checks | Chưa có thông báo xung đột cho người dùng (SCD0090, SCD0095), chưa báo phiên bản (GEN0305) | Thêm thông báo và giao diện phiên bản |

Ngoài bộ kiểm thử: ảnh Docker của B1 không chạy được vì `numpy` (phát lại) và `httpx` (USS) chỉ có trong `requirements-dev.txt`.
Đã chuyển sang `requirements.txt`.

## Còn lại

- Chạy với DSS và máy chủ cấp quyền của hệ sinh thái thật (khi có), có TLS.
- Kiểm thử F3411 (Network RID) là bước 8e.
