"""Bước 7e: nối thiết bị thật của trạm RIS. Kiểm bằng đầu ra mẫu của readsb, NUT, chrony, ptp4l, iproute2."""
from __future__ import annotations

import json
import socket
import threading
import time

from edge.sources import JsonUdp, parse_chrony, parse_pmc, parse_readsb, parse_route_dev, parse_upsc


class FakeAgent:
    def __init__(self):
        self.recs, self.power, self.link = [], None, None

    def record(self, r):
        self.recs.append(r)
        return True

    def set_power(self, p, m=None):
        self.power = (p, m)

    def set_link(self, b):
        self.link = b


READSB = {"now": 1796263200.5, "messages": 1234, "aircraft": [
    {"hex": "888123", "flight": "VJC123  ", "alt_baro": 3000, "alt_geom": 3150, "gs": 200.0, "track": 145.2,
     "lat": 11.31, "lon": 106.12, "seen_pos": 0.3, "rssi": -18.2},
    {"hex": "888456", "alt_baro": "ground", "lat": 10.8, "lon": 106.6, "seen_pos": 0.1, "rssi": -30.0},
    {"hex": "~2a0001", "alt_baro": 1000, "lat": 11.0, "lon": 106.0, "seen_pos": 0.2},
    {"hex": "888789", "alt_baro": 5000, "lat": 11.4, "lon": 106.2, "seen_pos": 12.0},
    {"hex": "888aaa", "alt_baro": 800, "seen": 0.4},
]}


def test_readsb_aircraft_json():
    last: dict = {}
    recs = parse_readsb(READSB, last)
    assert len(recs) == 1
    r = recs[0]
    assert r["icao24"] == "888123" and r["callsign"] == "VJC123"
    assert r["altitude"] == {"value": 960.1, "reference": "WGS84_ELLIPSOID"} and r["groundSpeed"] == 102.89
    assert r["time"]["tSource"] == "2026-12-03T02:00:00.200Z" and r["signalDbm"] == -18.2
    assert parse_readsb(READSB, last) == []  # cùng vị trí thì không gửi lại
    later = {**READSB, "now": READSB["now"] + 1}
    assert len(parse_readsb(later, last)) == 1


def test_upsc():
    online = "battery.charge: 100\nbattery.runtime: 9000\nups.status: OL\ndevice.model: Smart-UPS 1500\n"
    assert parse_upsc(online) == ("grid", 150.0, 100.0)
    assert parse_upsc("battery.charge: 61\nbattery.runtime: 4380\nups.status: OB DISCHRG\n") == ("ups", 73.0, 61.0)
    assert parse_upsc("ups.status: OB LB\n")[0] == "ups"


def test_clock_parsers():
    chrony = "C0A80101,192.168.1.1,2,1796263200.123456789,-0.000012345,0.000001,0.00002,-12.3,0.001,0.02,0.001,0.0005,64.2,Normal\n"
    assert parse_chrony(chrony) == (True, -12345.0)
    assert parse_chrony(chrony.replace("Normal", "Not synchronised"))[0] is False
    pmc = """sending: GET TIME_STATUS_NP
\t001122.fffe.334455-0 seq 0 RESPONSE MANAGEMENT TIME_STATUS_NP
\t\tmaster_offset              -87
\t\tingress_time               1796263200123456789
\t\tgmPresent                  true
"""
    assert parse_pmc(pmc) == (True, -87.0)


def test_route_dev():
    assert parse_route_dev("10.20.0.10 via 192.168.8.1 dev wwan0 src 192.168.8.100 uid 0 \\    cache ") == "wwan0"
    assert parse_route_dev("RTNETLINK answers: Network is unreachable") is None


def test_json_udp_bridge():
    ag = FakeAgent()
    b = JsonUdp(ag, port=0)
    stop = threading.Event()
    th = threading.Thread(target=b.run, args=(stop,), daemon=True)
    th.start()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rid = {"stream": "rid", "time": {"tSource": "2026-12-03T00:00:00.000Z"}, "transport": "bt5_long_range", "uasId": "SIM-1",
           "signalDbm": -71}
    s.sendto(json.dumps([rid, {"stream": "weather", "kind": "measured", "windSpeedMs": 4.2}]).encode(), ("127.0.0.1", b.port))
    s.sendto(b"not json", ("127.0.0.1", b.port))
    s.sendto(json.dumps({"stream": "telemetry"}).encode(), ("127.0.0.1", b.port))
    for _ in range(50):
        if len(ag.recs) == 2 and b.rejected == 2:
            break
        time.sleep(0.02)
    stop.set()
    th.join(2)
    assert [r["stream"] for r in ag.recs] == ["rid", "weather"] and b.rejected == 2
    assert "tStation" in ag.recs[0]["time"] and ag.recs[0]["time"]["tSource"] == "2026-12-03T00:00:00.000Z"
    assert b.health("rid", 30) == "ok" and b.health("spectrum", 30) == "down"


def test_field_test_report(tmp_path):
    """Biên bản gộp FT-1 và các phép thử; tiêu chí None là chưa kiểm, không làm phép thử không đạt."""
    import importlib.util
    import pathlib

    spec = importlib.util.spec_from_file_location("field_test", pathlib.Path(__file__).parent.parent / "tools" / "field_test.py")
    ft = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ft)
    (tmp_path / "ft1.json").write_text(json.dumps([{"check": "Đồng hồ", "ok": True, "detail": "lệch 180 ns"}]))
    (tmp_path / "FT-2.json").write_text(json.dumps({"test": "FT-2", "name": "Bình thường", "from": "a", "to": "b", "criteria": [
        ft.crit("Độ trễ p95", True, {"adsb": 0.31}, "≤ 3 s"), ft.crit("Màn hình", None, None, "x")]}))
    (tmp_path / "FT-4.json").write_text(json.dumps({"test": "FT-4", "name": "Lưu điện", "from": "a", "to": "b", "criteria": [
        ft.crit("Lưu điện ≥ 2 giờ", False, {"uoc_tinh_tong_phut": 95.0}, "≥ 120 phút")]}))
    md = ft.report(tmp_path, "RIS-1")
    assert "| FT-2 Bình thường | Đạt |" in md and "| FT-4 Lưu điện | **Không đạt** |" in md
    assert "| Độ trễ p95 | adsb: 0.31 | ≤ 3 s | Đạt |" in md and "| Màn hình |  | x | Không kiểm |" in md
    assert "| Đồng hồ | Đạt | lệch 180 ns |" in md
    assert ft.safety_streams({"streams": {"adsb": {"station_to_b1_s": {"p95": 0.2}, "source_to_station_s": {"p95": 0.5}},
                                          "status": {"station_to_b1_s": {"p95": 0.1}, "source_to_station_s": None}}}) == \
        {"adsb": 0.7, "status": 0.1}
