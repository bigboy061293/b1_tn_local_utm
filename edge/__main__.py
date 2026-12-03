"""Chạy phần mềm tại trạm RIS với thiết bị thật.

    python -m edge check --config /etc/b1-edge/station.toml   # kiểm trước khi chạy (thử thực địa FT-1)
    python -m edge run   --config /etc/b1-edge/station.toml

Mẫu cấu hình: `edge/station.example.toml`. Quy trình thử: `docs/field-test-ris.md`.
"""
from __future__ import annotations

import argparse
import json
import logging
import pathlib
import signal
import ssl
import sys
import threading
import time
import tomllib

import httpx

from edge.agent import EdgeUI, StationAgent
from edge.sources import ClockProbe, JsonUdp, LinkProbe, NutUps, ReadsbAdsb, storage_free_gb

log = logging.getLogger("edge")


def tls_context(ce: dict) -> ssl.SSLContext:
    """TLS 1.3 tới cổng vào (Mục 8.3), kiểm chứng chỉ máy chủ theo `ca`, gửi chứng chỉ trạm (`cert`, `key`)."""
    ctx = ssl.create_default_context(cafile=ce.get("ca"))
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    if "cert" in ce:
        ctx.load_cert_chain(ce["cert"], ce["key"])
    return ctx


class TokenSource:
    """Token của trạm từ bên cấp danh tính (OAuth 2.0 client credentials), giữ tới 60 s trước khi hết hạn.
    Thử nghiệm có thể dùng `static_file` (token đặt sẵn)."""

    def __init__(self, cfg: dict):
        self.cfg, self.tok, self.exp = cfg, None, 0.0

    def __call__(self) -> str:
        if "static_file" in self.cfg:
            return pathlib.Path(self.cfg["static_file"]).read_text().strip()
        if self.tok and time.time() < self.exp - 60:
            return self.tok
        secret = pathlib.Path(self.cfg["secret_file"]).read_text().strip()
        r = httpx.post(self.cfg["url"], data={"grant_type": "client_credentials", "client_id": self.cfg["client_id"],
                                              "client_secret": secret, **({"scope": self.cfg["scope"]} if "scope" in self.cfg else {})},
                       timeout=10, verify=ssl.create_default_context(cafile=self.cfg["ca"]) if "ca" in self.cfg else True)
        r.raise_for_status()
        d = r.json()
        self.tok, self.exp = d["access_token"], time.time() + float(d.get("expires_in", 300))
        return self.tok


class Station:
    """Gắn tác tử trạm với các nguồn thiết bị theo cấu hình."""

    def __init__(self, cfg: dict):
        st, ce = cfg["station"], cfg["central"]
        self.cfg = cfg
        self.token = TokenSource(cfg["token"])
        self.agent = StationAgent(st["id"], ce["url"], self.token, st["db"], verify=tls_context(ce),
                                  retention_h=st.get("retention_h", 72.0), status_extra=self.status_extra)
        self.stop = threading.Event()
        self.adsb = ReadsbAdsb(self.agent, cfg["adsb"]["source"]) if "adsb" in cfg else None
        self.bridge = JsonUdp(self.agent, cfg.get("bridge", {}).get("host", "127.0.0.1"), cfg.get("bridge", {}).get("port", 47006)) \
            if "bridge" in cfg else None
        self.ups = NutUps(self.agent, cfg["ups"]["name"]) if "ups" in cfg else None
        self.clock = ClockProbe(cfg["clock"].get("kind", "chrony"), cfg["clock"].get("max_offset_ms", 1.0) * 1e6) if "clock" in cfg else None
        self.link = LinkProbe(self.agent, ce["ip"], cfg["link"]) if "link" in cfg and "ip" in ce else None

    def sensors(self) -> dict:
        s = {}
        if self.adsb:
            s["adsb"] = self.adsb.health()
        if self.bridge:
            for stream, age in self.cfg["bridge"].get("expect", {}).items():  # ví dụ rid = 30 (giây không có bản tin thì báo down)
                s[stream] = self.bridge.health(stream, float(age))
        if self.ups:
            s["ups"] = "ok" if self.ups.last else "down"
        return s

    def status_extra(self) -> dict:
        out = {"storageFreeGb": storage_free_gb(str(pathlib.Path(self.cfg["station"]["db"]).parent)), "sensors": self.sensors()}
        if self.clock:
            out.update(self.clock.read())
        return out

    def start(self) -> None:
        self.agent.start()
        for src in (self.adsb, self.bridge, self.ups, self.link):
            if src:
                threading.Thread(target=src.run, args=(self.stop,), daemon=True, name=type(src).__name__).start()
        ui = self.cfg["station"].get("ui")
        if ui:
            host, port = ui.rsplit(":", 1)
            self.ui = EdgeUI(self.agent, host, int(port))
            log.info("màn hình tối thiểu: %s", self.ui.url)

    def close(self) -> None:
        self.stop.set()
        self.agent.stop()


def check(cfg: dict) -> list[dict]:
    """FT-1: kiểm từng thành phần trước khi chạy. Mỗi mục: tên, đạt hay không, chi tiết."""
    res = []

    def add(name, ok, detail):
        res.append({"check": name, "ok": bool(ok), "detail": detail})

    st = Station(cfg)
    try:
        if st.clock:
            c = st.clock.read()
            add("Đồng hồ đồng bộ (PTP/NTP)", c.get("ptpLocked"), f"lệch {c.get('ptpOffsetNs', 'không đọc được')} ns")
        else:
            add("Đồng hồ đồng bộ (PTP/NTP)", False, "chưa cấu hình [clock]: độ trễ đo được không tin được")
        try:
            tok = st.token()
            add("Lấy token của trạm", True, f"{len(tok)} ký tự")
        except Exception as e:  # noqa: BLE001
            add("Lấy token của trạm", False, str(e)[:200])
            tok = None
        if tok:
            try:
                t0 = time.perf_counter()
                r = st.agent.c.get(f"/ris/v1/stations/{cfg['station']['id']}/policy", headers={"Authorization": f"Bearer {tok}"})
                add("Nối trung tâm qua TLS, đọc chính sách", r.status_code == 200,
                    f"HTTP {r.status_code}, {1000 * (time.perf_counter() - t0):.0f} ms" + (f", mức {r.json().get('level')}" if r.status_code == 200 else ""))
            except httpx.HTTPError as e:
                add("Nối trung tâm qua TLS, đọc chính sách", False, f"{type(e).__name__}: {e}"[:200])
        if st.link:
            add("Đường truyền", st.link.poll_once() != "down", f"giao diện {st.link.dev}, {st.agent.backhaul}")
        if st.ups:
            try:
                u = st.ups.poll_once()
                add("Bộ lưu điện (NUT)", True, f"{u['power']}, pin {u['charge']}%, còn {u['minutes']} phút")
            except Exception as e:  # noqa: BLE001
                add("Bộ lưu điện (NUT)", False, str(e)[:200])
        if st.adsb:
            try:
                st.adsb.read()
                add("Bộ thu ADS-B (readsb)", True, f"{len(st.adsb.read().get('aircraft', []))} tàu bay đang thấy")
            except Exception as e:  # noqa: BLE001
                add("Bộ thu ADS-B (readsb)", False, str(e)[:200])
        if st.bridge:
            add("Cổng nhận cầu nối Remote ID, thời tiết", True, f"UDP {st.bridge.port}")
        free = storage_free_gb(str(pathlib.Path(cfg["station"]["db"]).parent))
        add("Ổ lưu tại trạm còn trống", free >= 5, f"{free} GB (72 giờ dữ liệu an toàn cần khoảng 1 GB)")
    finally:
        st.agent.c.close()
        if st.bridge:
            st.bridge.sock.close()
    return res


def main() -> int:
    ap = argparse.ArgumentParser(prog="python -m edge")
    ap.add_argument("cmd", choices=["run", "check"])
    ap.add_argument("--config", required=True)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # không ghi từng yêu cầu gửi lên
    cfg = tomllib.loads(pathlib.Path(a.config).read_text(encoding="utf-8"))
    if a.cmd == "check":
        res = check(cfg)
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            for r in res:
                print(f"{'ĐẠT' if r['ok'] else 'LỖI'}  {r['check']}: {r['detail']}")
        return 0 if all(r["ok"] for r in res) else 1
    st = Station(cfg)
    st.start()
    done = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: done.set())
    signal.signal(signal.SIGINT, lambda *_: done.set())
    done.wait()
    st.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
