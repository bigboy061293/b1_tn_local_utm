"""Nối thiết bị thật của trạm RIS vào `StationAgent` (thử thực địa bước 7, vận hành).

| Thiết bị | Cách nối | Lớp |
|---|---|---|
| Bộ thu ADS-B | readsb / dump1090-fa, đọc `aircraft.json` (HTTP hoặc tệp) mỗi 0,5 s | `ReadsbAdsb` |
| Bộ thu Broadcast Remote ID, trạm khí tượng, máy đo phổ | Cầu nối của nhà cung cấp gửi bản ghi I-06 dạng JSON qua UDP cục bộ | `JsonUdp` |
| Bộ lưu điện | NUT, lệnh `upsc <ups>` | `NutUps` |
| Đồng hồ | chrony (`chronyc -c tracking`) hoặc ptp4l (`pmc … GET TIME_STATUS_NP`) | `ClockProbe` |
| Đường truyền | Giao diện mạng của tuyến tới trung tâm (`ip -o route get <IP trung tâm>`) | `LinkProbe` |

Các hàm `parse_*` tách riêng để kiểm thử với đầu ra mẫu, không cần thiết bị.
"""
from __future__ import annotations

import json
import logging
import shutil
import socket
import subprocess
import threading
import time
import urllib.request

from edge.agent import iso

log = logging.getLogger(__name__)
FT_TO_M = 0.3048
STREAMS = ("adsb", "rid", "weather", "spectrum")


def _run(cmd: list[str], timeout: float = 3.0) -> str:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=True).stdout


# ---------------- ADS-B ----------------

def parse_readsb(doc: dict, last: dict[str, float], max_age_s: float = 2.0) -> list[dict]:
    """Bản ghi ADS-B I-06 cho các tàu bay có vị trí mới kể từ lần trước. `last`: icao → giờ nguồn đã gửi (sửa tại chỗ)."""
    now = float(doc.get("now", time.time()))
    out = []
    for a in doc.get("aircraft", []):
        hexid = str(a.get("hex", ""))
        if hexid.startswith("~") or "lat" not in a or "lon" not in a or a.get("seen_pos") is None:
            continue  # địa chỉ không phải ICAO (TIS-B), hoặc chưa có vị trí
        if a["seen_pos"] > max_age_s:
            continue
        t_src = round(now - float(a["seen_pos"]), 3)
        icao = hexid.upper()
        if last.get(icao) == t_src:
            continue
        if isinstance(a.get("alt_geom"), (int, float)):
            alt = {"value": round(a["alt_geom"] * FT_TO_M, 1), "reference": "WGS84_ELLIPSOID"}
        elif isinstance(a.get("alt_baro"), (int, float)):
            alt = {"value": round(a["alt_baro"] * FT_TO_M, 1), "reference": "AMSL"}  # độ cao khí áp, coi gần đúng là AMSL
        else:
            continue  # "ground" hoặc chưa có độ cao
        last[icao] = t_src
        rec = {"stream": "adsb", "time": {"tSource": iso(t_src), "tStation": iso(time.time())}, "icao24": icao,
               "position": {"lat": a["lat"], "lon": a["lon"]}, "altitude": alt, "signalDbm": float(a.get("rssi", -99.0))}
        if a.get("flight", "").strip():
            rec["callsign"] = a["flight"].strip()
        if "gs" in a:
            rec["groundSpeed"] = round(a["gs"] * 0.514444, 2)  # nút → m/s
        if "track" in a:
            rec["track"] = a["track"]
        out.append(rec)
    return out


class ReadsbAdsb:
    """Đọc `aircraft.json` của readsb mỗi `every_s` giây (URL http://… hoặc đường dẫn tệp, ví dụ /run/readsb/aircraft.json)."""

    def __init__(self, agent, source: str, every_s: float = 0.5):
        self.agent, self.source, self.every_s = agent, source, every_s
        self.last: dict[str, float] = {}
        self.ok_at: float | None = None
        self.sent = 0

    def read(self) -> dict:
        if self.source.startswith(("http://", "https://")):
            # URL do kỹ sư trạm cấu hình, chỉ http(s)
            with urllib.request.urlopen(self.source, timeout=2) as r:  # nosec B310
                return json.load(r)
        with open(self.source, encoding="utf-8") as f:
            return json.load(f)

    def poll_once(self) -> int:
        recs = parse_readsb(self.read(), self.last)
        for r in recs:
            self.agent.record(r)
        self.ok_at = time.monotonic()
        self.sent += len(recs)
        if len(self.last) > 5000:
            self.last.clear()
        return len(recs)

    def health(self) -> str:
        return "ok" if self.ok_at and time.monotonic() - self.ok_at < 5 else "down"

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.poll_once()
            except Exception as e:  # noqa: BLE001
                log.warning("ADS-B: %s", e)
            stop.wait(self.every_s)


# ---------------- Remote ID, thời tiết, phổ qua cầu nối ----------------

class JsonUdp:
    """Nhận bản ghi I-06 (một đối tượng hoặc mảng JSON mỗi gói) trên UDP cục bộ. Trạm tự gắn `tStation` nếu cầu nối chưa gắn."""

    def __init__(self, agent, host: str = "127.0.0.1", port: int = 47006):
        self.agent = agent
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, port))
        self.sock.settimeout(0.5)
        self.port = self.sock.getsockname()[1]
        self.seen: dict[str, float] = {}
        self.rejected = 0

    def handle(self, data: bytes) -> int:
        t_rx = iso(time.time())
        try:
            body = json.loads(data)
        except ValueError:
            self.rejected += 1
            return 0
        n = 0
        for r in body if isinstance(body, list) else [body]:
            if not isinstance(r, dict) or r.get("stream") not in STREAMS:
                self.rejected += 1
                continue
            r.setdefault("time", {}).setdefault("tStation", t_rx)
            self.agent.record(r)
            self.seen[r["stream"]] = time.monotonic()
            n += 1
        return n

    def health(self, stream: str, max_age_s: float) -> str:
        t = self.seen.get(stream)
        return "ok" if t and time.monotonic() - t < max_age_s else "down"

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                data, _ = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            self.handle(data)
        self.sock.close()


# ---------------- Bộ lưu điện ----------------

def parse_upsc(text: str) -> tuple[str, float | None, float | None]:
    """(power, phút còn lại, % pin) từ đầu ra `upsc`. OB (on battery) là chạy lưu điện."""
    kv = dict(line.split(": ", 1) for line in text.splitlines() if ": " in line)
    status = kv.get("ups.status", "").split()
    runtime = float(kv["battery.runtime"]) / 60 if "battery.runtime" in kv else None
    charge = float(kv["battery.charge"]) if "battery.charge" in kv else None
    return ("ups" if "OB" in status else "grid"), (round(runtime, 1) if runtime is not None else None), charge


class NutUps:
    def __init__(self, agent, ups: str, every_s: float = 5.0):
        self.agent, self.ups, self.every_s = agent, ups, every_s
        self.last: dict | None = None

    def poll_once(self) -> dict:
        power, minutes, charge = parse_upsc(_run(["upsc", self.ups]))
        self.agent.set_power(power, minutes if power == "ups" else None)
        self.last = {"power": power, "minutes": minutes, "charge": charge, "at": iso(time.time())}
        return self.last

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                self.poll_once()
            except Exception as e:  # noqa: BLE001
                log.warning("UPS: %s", e)
                self.last = None
            stop.wait(self.every_s)


# ---------------- Đồng hồ ----------------

def parse_chrony(csv: str) -> tuple[bool, float]:
    """(đã đồng bộ, độ lệch ns) từ `chronyc -c tracking`: trường 5 là độ lệch giây, trường cuối là trạng thái leap."""
    f = csv.strip().split(",")
    return f[-1] == "Normal", float(f[4]) * 1e9


def parse_pmc(text: str) -> tuple[bool, float]:
    """(có đồng hồ chủ, độ lệch ns) từ `pmc -u -b 0 'GET TIME_STATUS_NP'`."""
    kv = {}
    for line in text.splitlines():
        p = line.split()
        if len(p) == 2:
            kv[p[0]] = p[1]
    return kv.get("gmPresent") == "true", float(kv.get("master_offset", "nan"))


class ClockProbe:
    """Đồng hồ trạm khoá được khi đồng bộ và lệch không quá `max_offset_ns` (mặc định 1 ms; độ trễ đo ở mức 10 ms)."""

    def __init__(self, kind: str = "chrony", max_offset_ns: float = 1e6):
        self.kind, self.max_offset_ns = kind, max_offset_ns

    def read(self) -> dict:
        try:
            if self.kind == "ptp4l":
                synced, off = parse_pmc(_run(["pmc", "-u", "-b", "0", "GET TIME_STATUS_NP"]))
            else:
                synced, off = parse_chrony(_run(["chronyc", "-c", "tracking"]))
        except Exception as e:  # noqa: BLE001
            log.warning("đồng hồ: %s", e)
            return {"ptpLocked": False}
        return {"ptpLocked": bool(synced and abs(off) <= self.max_offset_ns), "ptpOffsetNs": round(off, 1)}


# ---------------- Đường truyền ----------------

def parse_route_dev(text: str) -> str | None:
    p = text.split()
    return p[p.index("dev") + 1] if "dev" in p else None


class LinkProbe:
    """Đường truyền đang dùng = giao diện của tuyến tới trung tâm, ánh xạ qua cấu hình (ví dụ eth0 → fiber, wwan0 → cellular)."""

    def __init__(self, agent, central_ip: str, interfaces: dict[str, str], every_s: float = 1.0):
        self.agent, self.central_ip, self.interfaces, self.every_s = agent, central_ip, interfaces, every_s
        self.dev: str | None = None

    def poll_once(self) -> str:
        try:
            self.dev = parse_route_dev(_run(["ip", "-o", "route", "get", self.central_ip]))
        except Exception:  # noqa: BLE001  (không có tuyến: mất đường truyền)
            self.dev = None
        backhaul = self.interfaces.get(self.dev or "", "down")
        self.agent.set_link(backhaul)
        return backhaul

    def run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            self.poll_once()
            stop.wait(self.every_s)


def storage_free_gb(path: str) -> float:
    return round(shutil.disk_usage(path).free / 1e9, 1)
