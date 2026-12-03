"""Diễn tập bộ công cụ thử thực địa trên bản sao số, trước khi mang ra trạm thật.

Chạy đúng phần mềm tại trạm (`python -m edge run`) và đúng `tools/field_test.py` như ngoài hiện trường. Chỉ thay thiết bị:
- readsb: tệp `aircraft.json` có một tàu bay bay qua;
- cầu nối Remote ID, thời tiết: gửi bản ghi I-06 qua UDP, Remote ID 1 Hz;
- `chronyc`, `upsc`, `ip`: lệnh giả đọc tệp trạng thái, để "rút cáp", "ngắt điện" bằng lệnh.

    B1_DATABASE_URL=… python tools/field_rehearsal.py --b1 http://127.0.0.1:8020 --central https://localhost:9444 \\
        --ca ca.pem --cert station.pem --key station.key --out /tmp/ft --l3-action "…" --l3-restore "…"

Cần B1 dùng khoá phát triển `.dev/jwks.json` (tools/dev_token.py). Chỉ dùng trên bản sao số.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import pathlib
import shlex
import socket
import subprocess
import sys
import threading
import time
import uuid

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

STUBS = {
    "chronyc": """#!/bin/sh
echo "C0A80101,10.20.0.1,2,$(date +%s).0,0.000000180,0.0000001,0.0000002,-1.2,0.001,0.01,0.0001,0.0001,16.0,Normal"
""",
    "upsc": """#!/usr/bin/env python3
import json, sys, time
s = json.load(open(%(state)r))
ob = s.get("power") == "OB"
rt = 9000 - (time.time() - s.get("t_ob", time.time())) * 2.0 if ob else 9000   # pin xả nhanh gấp đôi để diễn tập ngắn
print("battery.charge: %%d" %% max(0, rt / 90))
print("battery.runtime: %%d" %% max(0, rt))
print("ups.status: " + ("OB DISCHRG" if ob else "OL"))
""",
    "ip": """#!/usr/bin/env python3
import json, sys
dev = json.load(open(%(state)r)).get("link", "eth0")
if dev == "none":
    print("RTNETLINK answers: Network is unreachable", file=sys.stderr); sys.exit(2)
print("%%s via 10.0.0.1 dev %%s src 10.0.0.2 uid 0" %% (sys.argv[-1], dev))
""",
}


def set_state(state: pathlib.Path, kv: list[str]) -> None:
    s = json.loads(state.read_text()) if state.exists() else {}
    for item in kv:
        k, v = item.split("=", 1)
        s[k] = v
        if k == "power" and v == "OB":
            s["t_ob"] = time.time()
    state.write_text(json.dumps(s))


def make_tokens(db_url: str, station_id: str) -> tuple[str, str]:
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from b1.identity.models import RoleAssignment, UserAccount
    from tools.dev_token import AUDIENCE, ISSUER, KID, key
    import jwt

    sm = sessionmaker(create_engine(db_url))
    subs = {}
    with sm() as s:
        for role in ("ris_station", "corridor_head"):
            sub = f"ft-{role}-{uuid.uuid4().hex[:6]}"
            u = UserAccount(issuer=ISSUER, subject=sub, display_name=f"Diễn tập {role}")
            s.add(u)
            s.flush()
            s.add(RoleAssignment(user_id=u.id, role=role))
            subs[role] = sub
        s.commit()
    now = int(time.time())

    def tok(sub, **extra):
        return jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": sub, "iat": now, "exp": now + 3600, "auth_time": now,
                           "amr": ["pwd", "otp"], **extra}, key(), algorithm="RS256", headers={"kid": KID})
    return tok(subs["ris_station"], station_id=station_id), tok(subs["corridor_head"])


class Sensors(threading.Thread):
    """Một tàu bay ADS-B bay ngang trạm, một phương tiện phát Remote ID 1 Hz, thời tiết mỗi 10 s."""

    def __init__(self, aircraft_json: pathlib.Path, udp_port: int, uas_id: str):
        super().__init__(daemon=True)
        self.path, self.port, self.uas_id = aircraft_json, udp_port, uas_id
        self.stop = threading.Event()

    def run(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        t0, last_rid, last_wx = time.time(), 0.0, 0.0
        while not self.stop.is_set():
            t = time.time()
            k = (t - t0) / 600
            doc = {"now": t, "aircraft": [{"hex": "888ABC", "flight": "VJC9FT", "alt_baro": 9000, "alt_geom": 9150, "gs": 250.0,
                                           "track": 160.0, "lat": 11.5 - 0.3 * k, "lon": 106.0 + 0.1 * k, "seen_pos": 0.2, "rssi": -15.0}]}
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(doc))
            tmp.replace(self.path)
            if t - last_rid >= 1.0:
                last_rid = t
                rid = {"stream": "rid", "time": {"tSource": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t - 0.05)) +
                                                  f".{int(((t - 0.05) % 1) * 1000):03d}Z"},
                       "transport": "bt5_long_range", "uasId": self.uas_id, "signalDbm": -72.0,
                       "position": {"lat": 11.30 + 0.001 * math.sin(t / 30), "lon": 106.30}, "altitude": {"value": 80.0, "reference": "AGL"}}
                sock.sendto(json.dumps(rid).encode(), ("127.0.0.1", self.port))
            if t - last_wx >= 10:
                last_wx = t
                sock.sendto(json.dumps({"stream": "weather", "kind": "measured", "windSpeedMs": 3.4, "temperatureC": 29.0}).encode(),
                            ("127.0.0.1", self.port))
            self.stop.wait(0.5)


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "set":  # lệnh cho --action/--restore: set --state <tệp> link=wwan0 …
        set_state(pathlib.Path(sys.argv[3]), sys.argv[4:])
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--b1", required=True, help="B1 cho công cụ thử (tài khoản Trưởng bộ phận)")
    ap.add_argument("--central", required=True, help="địa chỉ trạm gửi lên (qua cổng vào 9443 nếu có)")
    ap.add_argument("--ca"), ap.add_argument("--cert"), ap.add_argument("--key")
    ap.add_argument("--station", default="RIS-1")
    ap.add_argument("--out", required=True, type=pathlib.Path)
    ap.add_argument("--baseline-min", type=float, default=2)
    ap.add_argument("--l4-min", type=float, default=3)
    ap.add_argument("--l3-min", type=float, default=1)
    ap.add_argument("--l3-action", required=True, help="lệnh làm trung tâm không tới được (ví dụ dừng cổng vào)")
    ap.add_argument("--l3-restore", required=True)
    a = ap.parse_args()
    out = a.out.resolve()
    work = out / "work"
    (work / "bin").mkdir(parents=True, exist_ok=True)
    state = work / "state.json"
    set_state(state, ["link=eth0", "power=OL"])
    for name, body in STUBS.items():
        p = work / "bin" / name
        p.write_text(body % {"state": str(state)} if "%(state)" in body else body)
        p.chmod(0o755)
    st_tok, ops_tok = make_tokens(os.environ["B1_DATABASE_URL"], a.station)
    (work / "station.token").write_text(st_tok)
    (work / "ops.token").write_text(ops_tok)
    uas = f"SIM-FT6-{uuid.uuid4().hex[:6].upper()}"
    sensors = Sensors(work / "aircraft.json", 47106, uas)
    sensors.start()
    time.sleep(1)
    central = {"url": a.central, "ip": "10.20.0.10"}
    central.update({k: getattr(a, k) for k in ("ca", "cert", "key") if getattr(a, k)})
    toml = "\n".join([
        "[station]", f'id = "{a.station}"', f'db = "{work / "records.sqlite"}"', 'ui = "127.0.0.1:8188"', "",
        "[central]", *[f'{k} = "{v}"' for k, v in central.items()], "",
        "[token]", f'static_file = "{work / "station.token"}"', "",
        "[adsb]", f'source = "{work / "aircraft.json"}"', "",
        "[bridge]", "port = 47106", "[bridge.expect]", "rid = 30", "weather = 60", "",
        "[ups]", 'name = "ups@localhost"', "", "[clock]", 'kind = "chrony"', "", "[link]", 'eth0 = "fiber"', 'wwan0 = "cellular"', ""])
    cfg = work / "station.toml"
    cfg.write_text(toml)
    env = {**os.environ, "PATH": f"{work / 'bin'}:{os.environ['PATH']}", "PYTHONPATH": str(ROOT)}
    chk = subprocess.run([sys.executable, "-m", "edge", "check", "--config", str(cfg), "--json"], env=env, cwd=ROOT, capture_output=True,
                         text=True)
    (out / "ft1.json").write_text(chk.stdout)
    print(chk.stdout)
    edge = subprocess.Popen([sys.executable, "-m", "edge", "run", "--config", str(cfg)], env=env, cwd=ROOT,
                            stdout=open(work / "edge.log", "w"), stderr=subprocess.STDOUT)
    me = f"{shlex.quote(sys.executable)} {shlex.quote(__file__)} set --state {shlex.quote(str(state))}"
    ft = [sys.executable, str(ROOT / "tools/field_test.py"), "--b1", a.b1, "--token-file", str(work / "ops.token"),
          "--station", a.station, "--out", str(out)]
    results = {}
    try:
        time.sleep(5)
        t_flight = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
        runs = [("baseline", ["--minutes", str(a.baseline_min)]),
                ("flight", ["--uas-id", uas, "--since", t_flight]),
                ("l1", ["--action", f"{me} link=wwan0", "--restore", f"{me} link=eth0", "--hold-s", "20"]),
                ("l4", ["--action", f"{me} power=OB", "--restore", f"{me} power=OL", "--minutes", str(a.l4_min), "--every-s", "10"]),
                ("l3", ["--action", a.l3_action, "--restore", a.l3_restore, "--minutes", str(a.l3_min), "--edge", "http://127.0.0.1:8188"])]
        for name, extra in runs:
            print(f"\n===== {name} =====", flush=True)
            r = subprocess.run(ft + [name, *extra], env=env, cwd=ROOT)
            results[name] = r.returncode
            time.sleep(10)
        subprocess.run(ft + ["report"], cwd=ROOT, stdout=subprocess.DEVNULL)
    finally:
        edge.terminate()
        edge.wait(10)
        sensors.stop.set()
    print(json.dumps(results))
    return 0 if all(v == 0 for v in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
