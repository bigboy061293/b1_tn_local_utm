# Thiết bị Network Remote ID (I-10) trên Raspberry Pi

Giao thức I-10 đang là bản tạm của B1 (chờ Phụ lục 07). Chưa có thiết bị bán sẵn chạy giao thức này, nên dùng một
Raspberry Pi gắn trên phương tiện bay làm thiết bị cấu hình giám hộ (guardian).

## Phần cứng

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
