# Thử thực địa một trạm RIS (bước 7)

Bước 7 (Mục 10.2) xong khi qua AT-09 và **có số đo độ trễ thực tế**. AT-09 đã chạy trên bản sao số (`docs/acceptance/step7.md`).
Tài liệu này hướng dẫn đội thử mang bộ công cụ ra một trạm RIS thật để đo:

- độ trễ thật từ trạm về B1;
- hành vi thật khi mất cáp quang, mất điện lưới, mất trung tâm;
- thời gian lưu điện thật (≥2 giờ).

Bộ công cụ gồm:

- **Phần mềm tại trạm** (`python -m edge`): chạy trên máy tính trạm, nối thiết bị thật (`edge/sources.py`).
- **`tools/field_test.py`**: chạy trên máy của người thử trong mạng vận hành. Đọc B1, chấm từng phép thử, lập biên bản.
- **`tools/field_rehearsal.py`**: diễn tập toàn bộ trên bản sao số trước khi ra trạm (kết quả ở
  `docs/acceptance/step7-field-rehearsal.md`).

Kết quả dự kiến từng phép thử (ước tính, chưa phải số đo) ở `docs/acceptance/step7-field-estimate.md`. Tệp đó sẽ được
bổ sung số đo thật sau khi chạy tại trạm.

## 1. Chuẩn bị

**Người:**

- 1 người thử: chạy công cụ, ghi biên bản.
- 1 kỹ sư công nghệ thông tin: mạng, chứng chỉ, cổng vào.
- 1 nhân viên tại trạm: rút cáp, ngắt điện.
- 1 tổ bay cho FT-6.
- Trưởng bộ phận xác nhận biên bản.

**Ở trung tâm:**

- B1 chạy với `B1_DEPLOYMENT=production` (hoặc staging), sau cổng vào `deploy/ingress/`.
- Tài khoản máy của trạm ở bên cấp danh tính có claim `station_id` (ví dụ `RIS-1`), vai trò `ris_station`.
- Chứng chỉ trạm do CA trạm cấp.
- Tài khoản Trưởng bộ phận hoặc kỹ sư công nghệ thông tin cho người thử. Lưu token vào tệp, đặt `B1_TOKEN_FILE`.

**Ở trạm (Linux):**

| Thiết bị | Phần mềm | Ghi chú |
|---|---|---|
| Bộ thu ADS-B 1090 MHz | readsb (hoặc dump1090-fa), chạy với `--write-json-every 0.5` | `aircraft.json` tại `http://127.0.0.1:8080/data/aircraft.json` |
| Bộ thu Broadcast Remote ID | Cầu nối của nhà cung cấp | Gửi bản ghi I-06 `rid` qua UDP `127.0.0.1:47006`, có `tSource` nếu bộ thu biết |
| Trạm khí tượng | Cầu nối | Như trên, bản ghi `weather` |
| Bộ lưu điện | NUT (`upsd`), kiểm bằng `upsc ups@localhost` | Cần `battery.runtime` |
| Đồng hồ | chrony (NTP/PTP qua PHC) hoặc ptp4l | Lệch ≤1 ms; nếu không, số đo độ trễ không tin được |
| Đường truyền | Cáp quang `eth0`, 4G/5G `wwan0` (tự chuyển khi mất cáp) | Tên giao diện ghi trong cấu hình |
| Máy tính trạm | Python 3.12, `pip install httpx` | Ổ trống ≥5 GB |

Chép thư mục `edge/` lên máy trạm. Sửa `edge/station.example.toml` thành `/etc/b1-edge/station.toml`.

## 2. Các phép thử

Chạy theo thứ tự. Mỗi phép thử ghi một tệp vào thư mục kết quả. Lệnh `report` gộp lại thành biên bản. Giờ ghi theo UTC.

### FT-1 Kiểm thiết bị trước khi chạy (trên máy trạm)

```
python -m edge check --config /etc/b1-edge/station.toml --json > ketqua/ft1.json
```

Phải đạt cả các mục:

- đồng hồ đồng bộ;
- lấy được token;
- nối được trung tâm qua TLS và đọc được chính sách;
- đường truyền;
- bộ lưu điện;
- bộ thu ADS-B;
- ổ trống.

Có mục không đạt thì sửa trước, không chạy tiếp. Đạt thì chạy `python -m edge run --config …` (nên dưới systemd).

### FT-2 Độ trễ khi bình thường (30 phút)

```
python tools/field_test.py --station RIS-1 --out ketqua/ baseline --minutes 30
```

Đạt khi:

- đồng hồ trạm đồng bộ;
- có ADS-B thật;
- độ trễ dữ liệu giám sát p95 (nguồn → trạm → B1) ≤3 s cho ADS-B, Remote ID, trạng thái, thời tiết;
- trạm không mất liên lạc quá 5 s.

Nên chạy vào giờ có tàu bay dân dụng qua vùng phủ.

### FT-3 Mất cáp quang (L1)

```
python tools/field_test.py --station RIS-1 --out ketqua/ l1 --hold-s 300
```

Công cụ bảo rút cáp quang, chờ Enter, đo:

- sau bao lâu B1 hiện L1;
- sau bao lâu trạm áp chính sách (giới hạn 30 s);
- video có hạ xuống 1080p không;
- dữ liệu an toàn có liên tục và dưới 0,15 Mbit/s không.

Sau thời gian giữ, công cụ bảo cắm lại cáp và đo lúc trở về L0.

### FT-4 Mất điện lưới (L4), lưu điện ≥2 giờ

```
python tools/field_test.py --station RIS-1 --out ketqua/ l4 --minutes 120
```

Ngắt aptomat nguồn vào bộ lưu điện. Mỗi 10 giây, công cụ ghi:

- phút lưu điện còn lại;
- camera, giám sát phổ có tắt không;
- dữ liệu an toàn có còn tới B1 không.

Để đủ 120 phút mới chứng minh được trực tiếp. Chạy ngắn hơn thì biên bản ghi "ước tính" (đã chạy + còn lại theo bộ lưu
điện), chỉ để tham khảo. Không để pin cạn hẳn: dừng khi còn khoảng 10%.

### FT-5 Trạm mất liên lạc trung tâm (L3)

```
python tools/field_test.py --station RIS-1 --out ketqua/ l3 --minutes 10 --edge http://<máy trạm>:8088
```

Kỹ sư công nghệ thông tin chặn đường từ trạm tới trung tâm, ví dụ tắt cổng 9443 ở cổng vào. Không chặn tại trạm, vì như vậy
là thử L2. Trong lúc chặn, mở màn hình tối thiểu tại trạm và chụp ảnh. Khi mở lại, công cụ đo:

- thời gian gửi bù hết bản ghi chờ;
- B1 có nhận bản ghi gửi bù không;
- dữ liệu (theo giờ trạm) có thủng không.

### FT-6 Bay thử có Remote ID qua vùng phủ

Một phương tiện có Broadcast Remote ID bay qua vùng phủ của trạm 10–15 phút. Ghi giờ cất cánh và hạ cánh, rồi chạy:

```
python tools/field_test.py --station RIS-1 --out ketqua/ flight --uas-id <UAS ID> --since <giờ cất cánh> --until <giờ hạ cánh>
```

Đạt khi:

- trạm nhận Remote ID của phương tiện, tần suất ≥1 Hz (Mục 8.1);
- độ trễ Remote ID p95 ≤3 s.

Số lần mất bản tin (khoảng giữa hai bản tin trên 1,5 s) được ghi lại để đánh giá vùng phủ, không làm phép thử không đạt.

### Biên bản

```
python tools/field_test.py --station RIS-1 --out ketqua/ report     # ghi ketqua/bien-ban.md
```

Gửi thư mục `ketqua/` về để đưa vào `docs/acceptance/`. Thư mục gồm các tệp JSON, `bien-ban.md` và ảnh chụp màn hình tối
thiểu.

## 3. Cách đo và giới hạn

- **Độ trễ trạm → B1** = giờ B1 nhận − giờ trạm gắn (`tStation`, theo PTP). **Nguồn → trạm** = `tStation − tSource`, lấy
  từ `seen_pos` của readsb hoặc giờ bộ thu Remote ID ghi. Cả hai chỉ đúng khi đồng hồ trạm và máy chủ B1 cùng đồng bộ. Công cụ
  ghi `ptpOffsetNs` của trạm vào biên bản.
- **p95 nguồn → B1** được lấy bằng tổng p95 của hai chặng, nên luôn lớn hơn hoặc bằng p95 thật.
- **Bản ghi gửi bù** không tính vào độ trễ.
- **Độ trễ tới màn hình điều hành** (cảnh báo ≤2 s) đã đo ở bước 4 và có ở chỉ số `b1_alert_latency_seconds` (bước 7c). Khi
  thử thực địa, đọc thêm trên Grafana.
- Bộ công cụ không đo chất lượng video. Video thuộc hệ thống camera.
