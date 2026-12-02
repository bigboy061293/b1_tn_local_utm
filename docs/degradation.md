# Suy giảm L1–L4 (Mục 8.4, AT-09)

## Mức của trạm

Dịch vụ thu dữ liệu trạm tính mức của từng trạm từ bản ghi trạng thái gần nhất và thời điểm nhận cuối:

| Mức | Điều kiện |
|---|---|
| L0 | Trạm gửi đều, đường truyền cáp quang, điện lưới |
| L1 | `backhaul = cellular` |
| L2 | Không nhận được trạng thái quá `station_timeout_s` (5 s) |
| L4 | `power = ups` |
| unknown | Trạm chưa gửi lần nào từ khi B1 chạy |

L3 (máy chủ trung tâm hỏng) do trạm tự xử lý vì lúc đó B1 không chạy.

## Phía B1 (`b1/degradation/`)

- **Chính sách cắt giảm** `GET /ris/v1/stations/{id}/policy` (I-06; chỉ tài khoản máy của đúng trạm). Thứ tự cố định: video,
  dữ liệu phụ trợ (giám sát phổ), dữ liệu an toàn; `safety.cut` luôn `false`.
  - L1: video 1080p ≤2.000 kbit/s, giữ dữ liệu an toàn 150 kbit/s.
  - L4: tắt video, camera, giám sát phổ.
  - Các mức khác: 4K.
  Mỗi chính sách có `version`. Trạm báo lại phiên bản đã áp trong bản trạng thái (`policyVersion`, `videoMode`, `cameraOn`,
  `spectrumOn`, `safetyKbps`, `upsMinutesLeft`, `bufferedRecords`). Quá `degradation_policy_grace_s` (30 s) chưa áp thì có cảnh
  báo `STATION_POLICY`.
- **L2:** các khối giáp trạm (khối có khoảng km chứa km của trạm) bị khoá xếp lịch chuyến mới.
  - Kỳ xếp lịch giữ yêu cầu ở trạng thái chờ (`STATION_DOWN`) nếu còn kỳ sau trước ngày bay. Nếu không còn kỳ nào thì yêu cầu
    không được xếp, kèm lý do.
  - Chuyến đang bay trong các khối đó có cảnh báo `SEGMENT_DEGRADED` (một cảnh báo cho mỗi trạm). Cảnh báo tự đóng khi trạm
    hoạt động lại.
- **L4:** nếu số phút lưu điện còn lại ít hơn thời gian bay còn lại của chuyến trong chặng thì có cảnh báo `SEGMENT_DEGRADED`
  (chủ thể `RIS-n:ups`).
- `GET /v1/surveillance/degradation` trả mức hành lang, từng trạm (mức, từ lúc nào, chặng, chính sách, đã áp chưa) và các khối bị
  khoá. Bản đồ trực tiếp hiện dải "Khoá xếp lịch chuyến mới", nhãn "chưa áp cắt giảm", video ở L1, camera, phổ, lưu điện ở L4.

## Phía trạm (`edge/agent.py`)

Phần mềm chạy trên máy tính trạm, giữa các bộ thu và B1:

- **Lưu và chuyển tiếp.** Mọi bản ghi ghi vào SQLite tại trạm trước, rồi gửi theo thứ tự lên `/ris/v1/stations/{id}/records`.
  - Không gửi được (mất đường truyền, trung tâm hỏng) thì giữ lại.
  - Khi liên lạc lại, trạm gửi bù với `backfill: true` và giữ nhãn thời gian gốc.
  - Trạm giữ 72 giờ.
- **Áp chính sách.**
  - Trạm đọc chính sách mỗi 5 s, và đọc ngay khi đổi đường truyền hoặc nguồn.
  - Khi trung tâm chưa kịp thấy thay đổi, trạm lấy mức nặng hơn giữa chính sách của trung tâm và chính sách tự tính tại chỗ (cùng
    bảng).
  - Giám sát phổ bị bỏ ngay tại trạm khi chính sách tắt. Dữ liệu an toàn không bao giờ bị bỏ.
- **Màn hình tối thiểu (L3).** `EdgeUI` phục vụ một trang và `/api/state` từ bộ nhớ trạm: vết ADS-B, Remote ID, liên lạc với trung
  tâm, số bản ghi chờ gửi bù. Màn hình chỉ để xem: không xếp lịch, không ra lệnh.

Bộ thu thật nối vào qua `record()`, `set_link()`, `set_power()`. Phần đóng gói, cài lên máy tính trạm và bộ chuyển đổi cho thiết
bị thật thuộc bộ công cụ thử thực địa.

## Thử

- `tests/test_degradation.py` và `tests/test_edge_agent.py`.
- AT-09 trên bản sao số: `python tools/at_step7_twin.py --ui`. Kết quả ở `docs/acceptance/step7.md`.
