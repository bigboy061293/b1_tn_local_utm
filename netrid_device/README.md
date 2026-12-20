# Thiết bị Network Remote ID (I-10): bản tham chiếu cho Linux nhúng

Giao thức I-10 đang là bản tạm của B1 (chờ Phụ lục 07), mô tả trong `api/i10-netrid-device.openapi.yaml`. Thiết bị I-10
**không bắt buộc là Raspberry Pi**: bất kỳ hệ thống nhúng nào gắn trên phương tiện, có đường dữ liệu di động và nói được
MAVLink với bộ điều khiển bay đều dùng được, ví dụ ESP32/MCU + module LTE, máy tính nhúng + module LTE, Pi + 4G.
Thư mục này là **bản tham chiếu bằng Python** cho thiết bị chạy Linux (Pi, máy tính nhúng). Thiết bị MCU tự cài giao thức
theo các yêu cầu dưới đây.

## Yêu cầu tối thiểu cho mọi thiết bị I-10

- HTTPS với TLS 1.3 tới cổng 443 của trung tâm, tin CA của trung tâm; đồng hồ đồng bộ (NTP hoặc GNSS): B1 từ chối chữ ký có `iat` lệch quá 30 s, lệnh có `exp` = `iat` + 30 s.
- Khoá riêng ES256 (P-256) sinh và giữ trên thiết bị; khoá công khai được Trưởng bộ phận duyệt khi đăng ký thiết bị.
- Ký mỗi yêu cầu: header `Authorization: Device <JWS ES256>` với các claim `sub` (mã thiết bị), `iat`, `jti` (không dùng lại), `htm`, `htu`, `bsha` (SHA-256 thân yêu cầu).
- Gửi heartbeat có vị trí 1 Hz; hỏi vòng dài lấy can thiệp (`GET …/interventions?after=&wait=`).
- Kiểm chữ ký JWS của can thiệp bằng khoá ký của B1 (`/v1/signing-keys`), `typ` = `b1.i10.intervention`, `aud` = mã
  thiết bị, `seq` tăng dần; sai bất kỳ điều nào thì từ chối và ack `rejected`.
- Chuyển LAND / RTL / HOLD sang bộ điều khiển bay (MAVLink: `MAV_CMD_NAV_LAND`, `MAV_CMD_NAV_RETURN_TO_LAUNCH`, chế độ
  LOITER) rồi ack `accepted` hoặc `rejected` kèm lý do.
- Đường di động tách khỏi liên kết điều khiển của khách (SIM riêng, khác nhà mạng nếu được).

Ca kiểm cho mọi loại thiết bị: TC-NR-01..04 trong kế hoạch kiểm thử (LAND tới FC thật khi tháo cánh, từ chối lệnh giả
100%, mất mạng 60 s, nguồn và nhiệt).

## Phần cứng (bản tham chiếu Pi)

- Raspberry Pi 4 hoặc 5 (hay Pi Zero 2 W cho phương tiện nhỏ), thẻ nhớ 16 GB, nguồn 5 V từ bộ nguồn của phương tiện.
- Modem 4G/5G (HAT hoặc USB) với **SIM riêng, khác nhà mạng nếu được** so với liên kết điều khiển của khách.
- Dây nối cổng TELEM2 của bộ điều khiển bay (PX4, ArduPilot) vào UART của Pi (`/dev/serial0`), 57600 baud.
  ArduPilot: `SERIAL2_PROTOCOL=2`; PX4: `MAV_1_CONFIG=TELEM 2`.

## Cài

```bash
sudo useradd -r -G dialout b1rid
sudo mkdir -p /opt/b1-rid /etc/b1-rid && sudo cp -r netrid_device /opt/b1-rid/
sudo python3 -m venv /opt/b1-rid/venv && sudo /opt/b1-rid/venv/bin/pip install httpx "pyjwt[crypto]" pymavlink
sudo /opt/b1-rid/venv/bin/python -m netrid_device keygen --device-id RID-0001 --key /etc/b1-rid/device.pem
sudo cp netrid_device/device.example.toml /etc/b1-rid/device.toml   # sửa id, uas_id, url của B1
sudo chown -R root:b1rid /etc/b1-rid && sudo chmod 640 /etc/b1-rid/*
sudo cp netrid_device/b1-netrid.service /etc/systemd/system/ && sudo systemctl enable --now b1-netrid
```

Lệnh `keygen` in khoá công khai. Trưởng bộ phận đăng ký thiết bị trong B1 (`POST /v1/netrid/devices`, profile `guardian`,
kèm UAS ID của phương tiện). Thiết bị hiện trực tuyến trong danh sách thiết bị khi nhịp tim tới.

## Đã thử

Trên bản sao số, với bộ điều khiển bay giả lập qua UDP: thiết bị gửi nhịp tim, nhận lệnh dừng LAND có chữ ký của B1,
chuyển thành `MAV_CMD_NAV_LAND` cho bộ điều khiển bay và xác nhận lên B1. Chưa thử trên bộ điều khiển bay thật.
