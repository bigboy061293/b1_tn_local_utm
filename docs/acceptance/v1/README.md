# Biên bản nghiệm thu phiên bản đầu tiên trên bản sao số (bước 8f)

Ngày chạy: 2026-12-03, 14:40–16:36 UTC. Mã: nhánh `claude/step8f-v1-acceptance` (từ `main` `6405a3c`, cộng các sửa ở mục
"Lỗi tìm ra"). Chạy bằng [`tools/v1_acceptance.sh`](../../../tools/v1_acceptance.sh): mỗi bài một bản B1 mới trên một CSDL
mới, cùng một máy. Mã thoát từng lần gọi: [`results.txt`](results.txt).

Đây là bản sao số (môi trường thử), chưa phải hiện trường. Đối chiếu với định nghĩa xong phiên bản đầu tiên ở
[v1-readiness.md](../../v1-readiness.md).

## Kết luận

**AT-01 đến AT-13: 13/13 qua trên bản sao số.** Hai bài còn một phần ngoài đội phần mềm:

- AT-06 ghi "đo tại hiện trường": số trên bản sao số đạt, số hiện trường chờ đội hiện trường.
- AT-10 cần "có biên bản đánh giá" của đơn vị đánh giá độc lập: phần kỹ thuật (MFA, nhật ký không sửa được) đạt.

Bộ kiểm thử tuân thủ: USS của B1 qua F3548 và F3411-22a, DSS InterUSS qua ở bước 1 (Mục 3). F-01 đến F-12 đều chạy (Mục 4).

## 1. Từng bài

| Mã | Tiêu chí (Đặc tả Mục 11) | Kết quả trên bản sao số | Biên bản |
|---|---|---|---|
| AT-01 | 100% bị chặn, có nhật ký | **Đạt**: 9/9 ca thiếu hồ sơ bị chặn, 9/9 có lý do đúng mã trong nhật ký | [at01-at04.md](at01-at04.md) |
| AT-02 | Mọi lịch huỷ hoặc dời; mọi phương tiện đang bay nhận lệnh hạ cánh trong ngưỡng | **Đạt**: nhiệm vụ kích hoạt 0,42 s; 3 phương tiện (HTTPS, MQTT, MAVLink) nhận lệnh ≤0,04 s, bắt đầu hạ ≤0,35 s; lịch trong vùng đều huỷ | [at02-at07-at08.md](at02-at07-at08.md) |
| AT-03 | Trạng thái ≤5 giây; gói dữ liệu đúng định dạng | **Đạt**: 39 lần đổi trạng thái, p95 306 ms; gói 10/10 mục kiểm | [at03.md](at03.md) |
| AT-04 | Chỉ 2 vai trò được phép cất cánh | **Đạt**: 25 lần thử; chỉ trực ban an toàn và trưởng bộ phận (có MFA) được phép | [at01-at04.md](at01-at04.md) |
| AT-05 | Network Remote ID ≥1 Hz trên 100% chiều dài; tỷ lệ đối chiếu | **Đạt**: bên hiển thị độc lập thấy chuyến 1.823/1.823 giây (100%) trên 54,71 km, 100% giây có vị trí mới; **tỷ lệ đối chiếu 100%**; độ trễ hiển thị p95 0,37 s | [at05.json](at05.json), cách đo ở [step8-at05.md](../step8-at05.md) |
| AT-06 | ≤2,0 s ở p95, đo tại hiện trường | **Đạt trên bản sao số**: 46 cảnh báo, p95 283 ms tính từ nhãn nguồn (HTTPS 283 ms, MQTT 86 ms, MAVLink 136 ms); 0 cảnh báo ngoài dự kiến. Hiện trường: chờ đo | [at06.json](at06.json), cách đo ở [step4.md](../step4.md) |
| AT-07 | Cảnh báo rồi hạ cánh; vượt ranh ≤50 m | **Đạt**: 3 trường hợp, cảnh báo trước 13 s, vượt ranh tối đa 32,4 m | [at02-at07-at08.md](at02-at07-at08.md) |
| AT-08 | Lệnh mỗi cấp tới đúng phương tiện, có nhật ký | **Đạt**: cấp 1 RTL, cấp 2 HOLD khối 2, cấp 3 LAND toàn hành lang; không phương tiện nhận sai; xác nhận ≤0,09 s, bắt đầu thi hành ≤0,41 s | [at02-at07-at08.md](at02-at07-at08.md) |
| AT-09 | Suy giảm L1–L4 đúng bảng Mục 8.4 | **Đạt**: L1 hạ video 1080p, L2 khoá xếp lịch qua chặng, L3 trạm giữ màn hình tối thiểu 31,8 s mất trung tâm và gửi bù khi có lại, L4 tắt camera và phổ, giữ dữ liệu an toàn | [at09.json](at09.json), cách đo ở [step7.md](../step7.md) |
| AT-10 | Có biên bản đánh giá; MFA chạy; nhật ký không sửa được | **Đạt phần kỹ thuật**: 53/53 lần gọi đặc quyền không MFA bị từ chối; 12/12 vai trò khi bắt buộc MFA; ứng dụng không sửa được nhật ký, mốc đầu chuỗi phát hiện ghi lại toàn chuỗi. **Biên bản: chờ đơn vị độc lập** | [at10.md](at10.md) |
| AT-11 | Phát lại ≤60 s; gói có mã băm; làm mờ; xuất đủ định dạng | **Đạt**: chuyến 30 phút (17.806 mẫu) mở phát lại 0,63 s, 10 Hz, đúng mã băm; trích xuất làm mờ, đủ định dạng | [at11-at12.md](at11-at12.md) |
| AT-12 | Xem được, không sửa được | **Đạt**: cơ quan quản lý đọc I-03 và màn hình; 68 thao tác ghi đều bị từ chối | [at11-at12.md](at11-at12.md) |
| AT-13 | Thay thành phần lưu trữ hoặc mô-đun kết nối không sửa lớp quy tắc | **Đạt**: 0 tệp lớp quy tắc đổi; bộ kiểm thử qua với kho `file` và `pg`, với I-02 `mock` và `manual` | [at13.md](at13.md) |

Chuỗi nhật ký kiểm toán nguyên vẹn ở cuối mọi bài có kiểm.

## 2. Lỗi tìm ra trong lần chạy này và đã sửa

| Lỗi | Thấy ở | Sửa |
|---|---|---|
| **Lệnh mới bị bỏ khỏi bộ kiểm thi hành.** Khi lệnh cấp 3 LAND đè lệnh cấp 1 RTL của cùng phương tiện, một mẫu telemetry đang xử lý lệnh RTL cũ xoá mục của chuyến khỏi bộ đệm, nên B1 không thấy phương tiện bắt đầu hạ cánh theo lệnh LAND (phương tiện vẫn nhận, xác nhận và hạ cánh) | AT-08 cấp 3, lần đầu | `b1/control/commands.py`: chỉ bỏ khỏi bộ đệm khi đúng là lệnh đang mở; thêm kiểm thử `test_stale_sample_of_older_command_keeps_newer_open` |
| Công cụ AT-08 và AT-06 luôn trả mã 0 kể cả khi không đạt | AT-08 lần đầu | Mã thoát theo kết quả |
| Công cụ AT-10 chạy hai bản B1 cùng cổng MAVLink; bản thứ nhất không bị dừng khi bản thứ hai lỗi | AT-10 lần đầu | Mỗi bản một cổng; dừng bản thứ nhất khi lỗi |
| Công cụ AT-04 chưa theo luồng hiện tại (kích hoạt khối, ca trực, xác nhận danh mục, `auth_time` để ký lại) | AT-04 lần đầu | Theo luồng hiện tại |

## 3. Bộ kiểm thử tuân thủ (không chạy lại ở bước này)

| Đối tượng | Bộ kiểm thử | Kết quả | Biên bản |
|---|---|---|---|
| DSS InterUSS (YugabyteDB) | uss_qualifier F3548, F3411 | Qua; lỗi còn lại do môi trường thử cục bộ | [d1-poc-results.md](../../d1-poc-results.md) |
| USS hành lang của B1 (F3548) | uss_qualifier F3548 | 33/35 yêu cầu đạt, 0 trượt; chạy lại trên mã 8e: 846 kiểm tra đạt, 0 trượt | [step8-uss-f3548.md](../step8-uss-f3548.md) |
| B1 là bên cung cấp Remote ID (F3411-22a) | uss_qualifier F3411-22a | 30/34 yêu cầu bắt buộc đạt; NET0220 (https) trượt do môi trường thử chạy http; 3 yêu cầu bộ kiểm thử chưa tự kiểm | [step8-netrid-f3411.md](../step8-netrid-f3411.md) |

Phần sửa ở bước 8f chỉ chạm thang dừng (`b1/control`), không chạm mã USS và Remote ID.

## 4. Chức năng F-01 đến F-12

Cả 12 chức năng chạy; chi tiết và phần còn chờ bên ngoài ở [v1-readiness.md](../../v1-readiness.md) Mục 1.

## 5. Ghi chú đo

- **CT-7 của phiên CT chạy kèm AT-06 không đạt, sát ngưỡng; không phải B1 chậm đi.** CT-7 là bài kiểm tra thiết bị của khách
  hàng (không phải tiêu chí AT-06): trong đoạn chạy tải, ≥99% khoảng cách giữa hai mẫu ≤300 ms. Theo nhãn nguồn đạt 100%; theo giờ
  B1 nhận được 98,97% ở lần đầu và 98,70% ở lần chạy lại (bước 4, ngày 2026-11-30: 99,7%). Đã kiểm sau khi merge:
  - Chi phí nhận một mẫu qua HTTPS (1.500 lần gọi, cùng máy): mã bước 4 trung bình 23,5 ms, mã hiện tại 24,1 ms, phần trong B1 cùng
    khoảng 11 ms. Không tăng.
  - Chạy A/B cùng máy, cùng tải, phiên CT 16 phút (`at_step4_twin.py --ct-duration 960`), lần lượt: mã hiện tại 98,5%, trễ nhận
    p95 191 ms; mã bước 4 (`63b3359`) **87,4%**, trễ nhận p95 9,9 s. Trên máy này hôm nay mã hiện tại tốt hơn mã bước 4.

  Vậy con số 99,7% ở bước 4 là trên máy thử lúc đó; máy thử hiện chậm hơn. Bộ phát của khách (`tools/ct_client.py`) chạy cùng máy,
  cùng tiến trình với 4 luồng tải. CT-7 chấm thiết bị thật của khách tại hiện trường, nên số quyết định là số đo hiện trường. B1
  chạy một tiến trình (giữ trạng thái giám sát trong bộ nhớ), nên máy chủ thật cần đủ nhân CPU cho B1 và PostgreSQL.
- AT-05: 24 mẫu telemetry cuối bị B1 từ chối 409 vì chuyến đã chuyển sang hạ cánh (công cụ gửi thêm 15 giây trên mặt đất sau khi
  tắt động cơ). ISA bị xoá 70,3 giây sau mẫu đã gửi cuối cùng, tức khoảng 60 giây sau mẫu B1 nhận cuối cộng một nhịp đồng bộ 5
  giây. Đối chiếu và độ phủ không bị ảnh hưởng.
- AT-06: độ trễ p95 từ nhãn nguồn 283 ms ở lần chạy cuối, 400 ms ở lần đầu (bước 4: 252 ms), đều xa ngưỡng 2 s.
- AT-07: trường hợp 25 m/s là tham khảo (vượt ranh 84,4 m do quãng hãm của mô hình phương tiện), như bước 5.

## 6. Còn lại trước vận hành (ngoài đội phần mềm hoặc cần hạ tầng thật)

- Biên bản đánh giá an ninh của đơn vị độc lập (AT-10); hồ sơ chuẩn bị ở [security-assessment.md](../../security-assessment.md).
- Số đo tại hiện trường: AT-06, AT-09 (ước tính ở [step7-field-estimate.md](../step7-field-estimate.md)).
- DSS, máy chủ cấp quyền và tên miền thật có TLS (NET0220); hằng số geoid và địa hình thật.
- Thời hạn lưu từng nhóm dữ liệu (UBND tỉnh), API I-02 của Bộ Công an, cách ghi số đăng ký Việt Nam trong Remote ID.
- CT-7 trên thiết bị thật của khách và máy chủ thật (Mục 5).

## Chạy lại

    TEST_CERTS=<monitoring>/build/test-certs B1_IMAGE=b1-api:uss tools/v1_acceptance.sh            # tất cả
    tools/v1_acceptance.sh at02-07-08 at06                                                         # một số bài

Cần sẵn PostgreSQL, MQTT, cổng vào TLS 8443 (xem đầu `tools/v1_acceptance.sh`); AT-05 cần thêm môi trường thử InterUSS. Cả lượt
mất khoảng 1 giờ 40 phút, chủ yếu là AT-06 (31 phút) và AT-05 (32 phút).
