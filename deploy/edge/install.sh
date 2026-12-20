#!/usr/bin/env bash
# Cài phần mềm trạm RIS lên máy tính trạm (Ubuntu/Debian), chạy như dịch vụ systemd.
#
#   sudo deploy/edge/install.sh RIS-1.tar.gz      # gói do trung tâm sinh: sudo b1ctl.sh station RIS-1
#
# Sau khi cài: sudo python3 -m edge check (xem lệnh in ra) để kiểm thiết bị, rồi theo docs/field-test-ris.md.
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "chạy bằng sudo"; exit 1; }
BUNDLE=${1:?"cần đường dẫn gói RIS-n.tar.gz"}
REPO=$(cd "$(dirname "$0")/../.." && pwd)
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq python3 python3-venv chrony nut-client >/dev/null
id b1edge >/dev/null 2>&1 || useradd -r -s /usr/sbin/nologin b1edge
install -d -o b1edge -g b1edge -m 750 /var/lib/b1-edge
install -d -m 755 /opt/b1-edge
cp -r "$REPO/edge" /opt/b1-edge/
[ -d /opt/b1-edge/venv ] || python3 -m venv /opt/b1-edge/venv
/opt/b1-edge/venv/bin/pip install -q httpx
tmp=$(mktemp -d); tar -C "$tmp" -xzf "$BUNDLE"; src=$(find "$tmp" -mindepth 1 -maxdepth 1 -type d | head -1)
install -d -o root -g b1edge -m 750 /etc/b1-edge
for f in station.toml ca.pem station.pem; do install -o root -g b1edge -m 640 "$src/$f" /etc/b1-edge/; done
for f in station.key client-secret; do install -o root -g b1edge -m 640 "$src/$f" /etc/b1-edge/; done
rm -rf "$tmp"
install -m 644 "$REPO/deploy/edge/b1-edge.service" /etc/systemd/system/b1-edge.service
systemctl daemon-reload
systemctl enable --now b1-edge
echo "đã cài. Kiểm thiết bị: cd /opt/b1-edge && sudo -u b1edge venv/bin/python -m edge check --config /etc/b1-edge/station.toml"
echo "Nhật ký: journalctl -u b1-edge -f ; màn hình tối thiểu: http://<máy trạm>:8088/"
