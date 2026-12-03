"""Chạy AT-08, AT-07, AT-02 (bước 5) trên bản sao số qua API của một B1 đang chạy.

Đặc tả B1 v0.1, Mục 10.2 bước 5: "AT-02, AT-07, AT-08 qua trên bản sao số". Phương tiện là `twin.vehicle.Vehicle`
(động học có trạng thái, thi hành lệnh), mỗi phương tiện nối B1 qua một kênh I-07 như trạm điều khiển của khách:
HTTPS (hỏi vòng dài), MQTT 5, MAVLink v2 trên UDP có ký. Mọi lệnh đi qua đường thật: B1 ký, phát, phương tiện kiểm chữ ký,
xác nhận, B1 thấy thi hành qua telemetry.

1. AT-08 thang dừng: bốn phương tiện ở bốn khối (HTTPS, MQTT, MAVLink, HTTPS) và một chuyến đã cho phép chưa bay ở khối 2.
   Cấp 1 RTL cho một phương tiện; cấp 2 HOLD cho khối 2; cấp 3 LAND toàn hành lang. Kiểm: đúng phương tiện nhận, không phương
   tiện nào nhận lệnh không dành cho mình, chuyến chưa bay bị rút cho phép, có nhật ký kiểm toán cho lệnh dừng và từng lệnh.
2. AT-07 rào địa lý: ba phương tiện bay ra khỏi khối (ngang phải, dọc sang khối 2, ngang trái) ở 15 m/s; một lần thêm ở
   25 m/s để xem giới hạn (không tính vào kết quả). Kiểm: cảnh báo sắp chạm ranh trước khi vượt, B1 tự gửi lệnh hạ cánh một
   lần, phương tiện vượt ranh không quá 50 m (đo trên quỹ đạo thật của bản sao số và trên telemetry B1 lưu).
3. AT-02 nhiệm vụ: ba phương tiện đang bay ở khối 1 và 2, một chuyến đã cho phép chưa bay, một lịch ngày mai do kỳ xếp lịch
   thật tạo, một chuyến ở khối 3 ngoài vùng nhiệm vụ. Kiểm: mọi lịch trong vùng và thời gian bị huỷ, yêu cầu được quyền đặt lại
   và khách được báo; mọi phương tiện đang bay nhận lệnh hạ cánh ≤5 s, bắt đầu hạ ≤30 s; kỳ xếp lịch sau đó không xếp vào vùng.

    B1_DATABASE_URL=... B1_JWKS_FILE=.dev/jwks.json B1_OIDC_ISSUER=https://idp.b1.local/realms/b1 \\
      B1_MQTT_URL=mqtt://localhost:1883 B1_MAVLINK_UDP_PORT=14560 uvicorn --factory b1.app:create_app --port 8011
    python tools/at_step5_twin.py --base http://localhost:8011
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import pathlib
import subprocess
import sys
import time
import uuid

import httpx
import numpy as np
import shapely
from shapely.geometry import Point, shape

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from b1.identity.roles import Role  # noqa: E402
from tools.at_step3_twin import B1, TZ, onboard  # noqa: E402
from tools.at_step4_twin import CHECK, token  # noqa: E402
from tools.dev_token import ISSUER  # noqa: E402
from twin import sim  # noqa: E402
from twin.vehicle import Fleet, HttpsLink, Jwks, MavlinkLink, MqttLink, Vehicle  # noqa: E402

ACK_LIMIT_S, EXEC_LIMIT_S, OVERSHOOT_LIMIT_M = 5.0, 30.0, 50.0
LINE = sim.centerline_utm()


def log(*x):
    print(dt.datetime.now().strftime("%H:%M:%S"), *x, file=sys.stderr, flush=True)


def pt(km: float, off: float = 0.0) -> tuple[float, float]:
    """Điểm UTM tại Km `km` trên tim tuyến, lệch `off` m sang phải hướng bay."""
    d = km * 1000.0
    p, q = LINE.interpolate(d), LINE.interpolate(min(d + 1.0, LINE.length))
    if p.equals(q):
        q, p = p, LINE.interpolate(d - 1.0)
    ux, uy = q.x - p.x, q.y - p.y
    n = math.hypot(ux, uy)
    return p.x + uy / n * off, p.y - ux / n * off


def along(km0: float, km1: float, step_km: float = 0.5) -> list[tuple[float, float]]:
    n = max(1, int(abs(km1 - km0) / step_km))
    return [pt(km0 + (km1 - km0) * i / n) for i in range(n + 1)]


def ts(s: str | None) -> float | None:
    return None if s is None else dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def wait(fn, timeout: float, every: float = 0.2):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(every)
    return fn()


class Run:
    def __init__(self, a):
        self.a, self.tag, self.b1 = a, uuid.uuid4().hex[:6], B1(a.base)
        self.fleet = Fleet()
        self.fleet.start()
        self.sysid = 40
        self.links: dict[str, tuple[Vehicle, object]] = {}

    # ---------- chuẩn bị ----------

    def setup(self):
        b1, tag = self.b1, self.tag
        admin = f"at5-admin-{tag}"
        subprocess.run([sys.executable, "-m", "b1.admin", "bootstrap", "--issuer", ISSUER, "--subject", admin, "--name", "Quản trị AT-5"],
                       check=True, cwd=ROOT, env={**os.environ}, capture_output=True)
        corridor = b1.ok("POST", "/v1/organizations", admin, json={"name": f"Hành lang bước 5 {tag}", "kind": "corridor"}).json()["id"]
        staff = {}
        for role in (Role.CORRIDOR_HEAD, Role.DUTY_SAFETY_OFFICER, Role.FLIGHT_TEST_TECHNICIAN, Role.AUDITOR, Role.REGULATOR):
            sub = f"at5-{role.value}-{tag}"
            uid = b1.ok("POST", "/v1/users", admin, json={"issuer": ISSUER, "subject": sub, "display_name": f"{role.value} AT-5",
                                                           "org_id": corridor, "roles": [role.value]}).json()["id"]
            staff[role] = (sub, uid)
        self.head, head_id = staff[Role.CORRIDOR_HEAD]
        self.dso, self.aud, self.reg = staff[Role.DUTY_SAFETY_OFFICER][0], staff[Role.AUDITOR][0], staff[Role.REGULATOR][0]
        now = dt.datetime.now(TZ)
        b1.ok("POST", "/v1/duty/shifts", self.head, json={"user_id": head_id, "role": "corridor_head",
                                                          "starts_at": (now - dt.timedelta(minutes=1)).isoformat(),
                                                          "ends_at": (now + dt.timedelta(hours=6)).isoformat()})
        self.o = onboard(b1, admin, self.head, staff[Role.FLIGHT_TEST_TECHNICIAN][0], tag)
        self.cust_tok = token(self.o["customer"], scope="telemetry:write")
        self.jwks = Jwks(self.a.base)
        t0 = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
        acts = {x["block_id"] for x in b1.ok("GET", "/v1/airspace/activations", self.head).json()["items"]
                if x["state"] == "active" and ts(x["ends_at"]) > time.time() + 3 * 3600}
        for block in ("block-1", "block-2", "block-3", "block-4"):
            if block in acts:
                continue
            act = b1.ok("POST", "/v1/airspace/activations", self.head, json={
                "block_id": block, "starts_at": (t0 - dt.timedelta(minutes=5)).isoformat(),
                "ends_at": (t0 + dt.timedelta(hours=4)).isoformat()}).json()
            sha = b1.ok("GET", f"/v1/airspace/activations/{act['id']}/package", self.head).headers["X-Package-SHA256"]
            b1.ok("POST", f"/v1/airspace/activations/{act['id']}/coordination", self.head, json={
                "result": "approved", "package_sha256": sha, "reference": f"CV-AT5-{tag}-{block}", "counterpart": "Bản sao số (giả lập I-05)"})
            b1.ok("POST", f"/v1/airspace/activations/{act['id']}/activate", self.head)
        geof = b1.ok("GET", "/v1/airspace/geofence", self.head).json()["features"]
        self.keep_in = {f["properties"]["block_id"]: shapely.transform(shape(f["geometry"]), lambda c: np.column_stack(sim.TO_UTM(c[:, 0], c[:, 1])))
                        for f in geof if f["properties"].get("kind") == "keep_in"}
        log("chuẩn bị xong")

    def flight(self, blocks: list[str], uas: str | None = None, start_in_min: int = 2, clear: bool = True) -> str:
        cmd = [sys.executable, "-m", "b1.admin", "twin-flight", "--uas-id", uas or f"SIM5{uuid.uuid4().hex[:8].upper()}",
               "--customer-id", self.o["customer_id"], "--start-in-min", str(start_in_min), "--minutes", "120"]
        for b in blocks:
            cmd += ["--block", b]
        out = subprocess.run(cmd, check=True, cwd=ROOT, env={**os.environ, "B1_ALLOW_TWIN_TOOLS": "1"}, capture_output=True, text=True)
        fid = out.stdout.strip().splitlines()[-1]
        if clear:
            self.b1.ok("POST", f"/v1/flights/{fid}/takeoff-clearance", self.dso, json={**CHECK, "confirm": True})
        return fid

    def fly(self, name: str, channel: str, blocks: list[str], route: list[tuple[float, float]], speed: float = 15.0) -> str:
        uas = f"SIM5{channel[:2].upper()}{uuid.uuid4().hex[:6].upper()}"
        fid = self.flight(blocks, uas)
        v = Vehicle(fid, uas, route, speed=speed, alt=100.0, name=name)
        if channel == "https":
            link = HttpsLink(v, self.a.base, self.cust_tok, self.jwks)
        elif channel == "mqtt":
            h, p = self.a.mqtt.split(":")
            link = MqttLink(v, h, int(p), self.jwks)
        else:
            self.sysid += 1
            key = os.urandom(32)
            self.b1.c.post(f"/telemetry/v1/flights/{fid}/mavlink", headers={"Authorization": f"Bearer {self.cust_tok}"},
                           json={"sysid": self.sysid, "signing_key_hex": key.hex()}).raise_for_status()
            h, p = self.a.mavlink.split(":")
            link = MavlinkLink(v, h, int(p), self.sysid, key)
        self.fleet.add(v, link)
        self.links[fid] = (v, link)
        return fid

    def state(self, fid: str) -> str:
        return self.b1.ok("GET", f"/v1/flights/{fid}", self.aud).json()["state"]

    def airborne(self, fids: list[str], timeout: float = 15) -> bool:
        return bool(wait(lambda: all(self.state(f) == "airborne" for f in fids), timeout, 0.5))

    def commands(self, fid: str) -> list[dict]:
        return self.b1.ok("GET", "/v1/commands", self.aud, params={"flight_id": fid}).json()["items"]

    def stop(self, body: dict) -> dict:
        r = self.b1.call("POST", "/v1/stops", self.dso, json=body)
        assert r.status_code == 201, r.text
        return r.json()

    def received(self, fid: str) -> list[dict]:
        return [e for e in self.links[fid][0].events if e["event"] == "received"]

    def cmd_report(self, c: dict) -> dict:
        v = self.links.get(c["flight_id"], (None,))[0]
        got = None
        if v:
            for e in v.events:
                if e["event"] == "received" and (e["command_id"] == c["id"] or (e["command_id"] == f"mav-{c['kind']}"
                                                                                  and e["t"] >= ts(c["issued_at"]) - 0.5)):
                    got = e
                    break
        return {"command_id": c["id"], "flight_id": c["flight_id"], "vehicle": v.name if v else None, "kind": c["kind"],
                "source": c["source"], "state": c["state"], "ack_channel": c["ack_channel"],
                "to_vehicle_s": round(got["t"] - ts(c["issued_at"]), 3) if got else None,
                "ack_s": c["latency_s"]["ack"], "executing_s": c["latency_s"]["executing"], "completed_s": c["latency_s"]["completed"],
                "sends": [s["channel"] for s in c["sends"]]}

    def audit_for(self, target_id: str) -> list[str]:
        return [x["action"] for x in self.b1.ok("GET", "/v1/audit", self.aud, params={"target_id": target_id}).json()["items"]]

    def lift(self, stop_id: str) -> int:
        return self.b1.call("POST", f"/v1/stops/{stop_id}/lift", self.dso, json={
            "reference": f"BCT-AT5-{self.tag}", "confirmed_by": "Ban công tác liên ngành (giả lập)"}).status_code

    # ---------- AT-08 ----------

    def at08(self) -> dict:
        log("AT-08")
        A = self.fly("A khối 1 HTTPS", "https", ["block-1"], along(3, 13))
        B = self.fly("B khối 2 MQTT", "mqtt", ["block-2"], along(18, 28))
        C = self.fly("C khối 3 MAVLink", "mavlink", ["block-3"], along(32, 41))
        D = self.fly("D khối 4 HTTPS", "https", ["block-4"], along(44, 53))
        E = self.flight(["block-2"])  # đã cho phép, chưa bay
        fl = {A: "A", B: "B", C: "C", D: "D"}
        ok_air = self.airborne([A, B, C, D])
        time.sleep(3)
        levels = []

        def level(no: int, body: dict, expect: set[str], expect_suspended: set[str], settle: float):
            before = {f: {c["id"] for c in self.commands(f)} for f in fl}
            t0 = time.time()
            s = self.stop(body)
            got = wait(lambda: all(any(c["acked_at"] for c in self.commands(f) if c["id"] not in before[f]) for f in expect), 10)
            time.sleep(settle)
            new = {f: [c for c in self.commands(f) if c["id"] not in before[f]] for f in fl}
            reports = [self.cmd_report(c) for f in fl for c in new[f]]
            wrong = sorted(fl[f] for f in fl if new[f] and f not in expect)
            missing = sorted(fl[f] for f in expect if not new[f])
            # Phương tiện nhận được gì sau lúc ra lệnh (từ chính phía phương tiện)
            veh = {fl[f]: [e["command"] for e in self.received(f) if e["t"] >= t0] for f in fl}
            veh_wrong = sorted(k for k, v in veh.items() if v and k not in {fl[f] for f in expect})
            stop = self.b1.ok("GET", f"/v1/stops/{s['id']}", self.aud).json()
            susp = set(stop["suspended_flight_ids"])
            trail = {r["command_id"]: self.audit_for(r["command_id"]) for r in reports}
            stop_audit = self.audit_for(s["id"])
            ok = (bool(got) and not wrong and not missing and not veh_wrong and susp == expect_suspended
                  and all(r["ack_s"] is not None and r["ack_s"] <= ACK_LIMIT_S for r in reports)
                  and all(r["executing_s"] is not None and r["executing_s"] <= EXEC_LIMIT_S for r in reports)
                  and "control.stop.issue" in stop_audit
                  and all({"control.command.issue", "control.command.ack"} <= set(t) for t in trail.values()))
            levels.append({"level": no, "ref": s["ref"], "action": body["action"], "scope": body.get("block_id") or body.get("flight_id") or "hành lang",
                           "expected_vehicles": sorted(fl[f] for f in expect), "commands": reports, "wrong_flights": wrong,
                           "missing": missing, "vehicle_side_received": veh, "vehicle_wrong": veh_wrong,
                           "suspended": sorted(susp), "expected_suspended": sorted(expect_suspended),
                           "stop_audit": stop_audit, "command_audit": trail, "pass": ok})
            log(f"cấp {no}", "đạt" if ok else "KHÔNG ĐẠT")
            return s

        s1 = level(1, {"level": 1, "action": "RTL", "reason": "AT-08 dừng thiết bị: phương tiện A quay về", "flight_id": A}, {A}, set(), 4)
        s2 = level(2, {"level": 2, "action": "HOLD", "reason": "AT-08 dừng khối 2: giữ tại chỗ", "block_id": "block-2"}, {B}, {E}, 4)
        s3 = level(3, {"level": 3, "action": "LAND", "reason": "AT-08 dừng toàn hành lang: hạ cánh", "flight_id": None},
                   {A, B, C, D}, set(), 4)
        landed = wait(lambda: all(not self.links[f][0].armed for f in fl), 120, 1)
        time.sleep(12)  # B1 thấy tắt động cơ ≥10 s rồi chuyển chuyến sang đã hạ cánh
        final = {fl[f]: self.state(f) for f in fl}
        completed = {fl[f]: [c["state"] for c in self.commands(f)] for f in fl}
        e_state = self.state(E)
        lifts = {s2["ref"]: self.lift(s2["id"]), s3["ref"]: self.lift(s3["id"])}
        e_after = self.state(E)
        ok = ok_air and all(x["pass"] for x in levels) and bool(landed) and e_state == "suspended" and e_after == "scheduled" \
            and all(v == 200 for v in lifts.values())
        return {"flights": {k: f for f, k in fl.items()} | {"E (đã cho phép, chưa bay)": E}, "levels": levels,
                "all_landed": bool(landed), "flight_states_end": final, "command_states_end": completed,
                "E_state_after_stops": e_state, "lift_http": lifts, "E_state_after_lift": e_after, "level1_stop_state": s1["state"],
                "pass": ok}

    # ---------- AT-07 ----------

    def outside_m(self, poly, x: float, y: float) -> float:
        p = Point(x, y)
        return 0.0 if poly.contains(p) else poly.exterior.distance(p)

    def at07(self) -> dict:
        log("AT-07")
        cases = [("ngang phải, HTTPS, 15 m/s", "https", "block-1", [pt(7, 2750), pt(7, 4500)], 15.0, True),
                 ("dọc sang khối 2, MQTT, 15 m/s", "mqtt", "block-1", along(14.25, 17.0), 15.0, True),
                 ("ngang trái, MAVLink, 15 m/s", "mavlink", "block-3", [pt(36, -2750), pt(36, -4500)], 15.0, True),
                 ("ngang phải, HTTPS, 25 m/s (tham khảo)", "https", "block-4", [pt(48, 2650), pt(48, 4500)], 25.0, False)]
        fids = []
        for name, ch, block, route, speed, _ in cases:
            fids.append(self.fly(name, ch, [block], route, speed))
        self.airborne(fids)
        wait(lambda: all(not self.links[f][0].armed for f in fids), 150, 1)
        time.sleep(12)  # B1 thấy tắt động cơ ≥10 s rồi chuyển chuyến sang đã hạ cánh
        out = []
        for (name, ch, block, route, speed, counted), fid in zip(cases, fids):
            v, _ = self.links[fid]
            poly = self.keep_in[block]
            al = self.b1.ok("GET", "/v1/alerts", self.aud, params={"flight_id": fid}).json()["items"]
            near = sorted((a for a in al if a["kind"] == "GEOFENCE_NEAR"), key=lambda a: a["t_source"] or "")
            bnd = sorted((a for a in al if a["kind"] == "BOUNDARY"), key=lambda a: a["t_source"] or "")
            cmds = self.commands(fid)
            geo_cmds = [c for c in cmds if c["source"] == "geofence"]
            true_max = max((self.outside_m(poly, x, y) for _, x, y, _, _ in v.track), default=0.0)
            tel = self.b1.ok("GET", f"/v1/flights/{fid}/telemetry", self.aud).json()["items"]
            stored_max = max((self.outside_m(poly, *sim.TO_UTM(s["lon"], s["lat"])) for s in tel), default=0.0)
            t_breach = next((t for t, x, y, _, _ in v.track if self.outside_m(poly, x, y) > 0), None)
            c = geo_cmds[0] if geo_cmds else None
            got = next((e for e in v.events if e["event"] == "received"), None)
            rep = {"case": name, "channel": ch, "block": block, "speed_ms": speed, "counted": counted, "flight_id": fid,
                   "warned_before_breach": bool(near) and bool(bnd) and ts(near[0]["t_source"]) < ts(bnd[0]["t_source"]),
                   "warn_lead_s": round(ts(bnd[0]["t_source"]) - ts(near[0]["t_source"]), 2) if near and bnd else None,
                   "geofence_commands": len(geo_cmds), "command": c and c["kind"],
                   "breach_to_vehicle_s": round(got["t"] - ts(bnd[0]["t_source"]), 3) if got and bnd else None,
                   "breach_true_to_vehicle_s": round(got["t"] - t_breach, 3) if got and t_breach else None,
                   "command_ack_s": c and c["latency_s"]["ack"], "command_executing_s": c and c["latency_s"]["executing"],
                   "max_outside_true_m": round(true_max, 1), "max_outside_stored_m": round(stored_max, 1),
                   "boundary_alert_outside_m": bnd[0]["data"].get("outside_m") if bnd else None,
                   "landed": not v.armed, "state_end": self.state(fid)}
            rep["pass"] = (rep["warned_before_breach"] and rep["geofence_commands"] == 1 and rep["command"] == "LAND"
                           and rep["landed"] and rep["state_end"] == "landed" and true_max <= OVERSHOOT_LIMIT_M and stored_max <= OVERSHOOT_LIMIT_M)
            out.append(rep)
            log(name, "đạt" if rep["pass"] else "không đạt", rep["max_outside_true_m"], "m")
        return {"cases": out, "limit_m": OVERSHOOT_LIMIT_M, "vehicle_model": {"brake_ms2": 4.0, "descent_ms": 1.5, "react_s": 0.3},
                "pass": all(r["pass"] for r in out if r["counted"])}

    # ---------- AT-02 ----------

    def at02(self) -> dict:
        log("AT-02")
        b1 = self.b1
        tomorrow = (dt.datetime.now(TZ) + dt.timedelta(days=1)).date()
        req = b1.ok("POST", "/v1/scheduling/requests", self.o["customer"], json={
            "aircraft_id": self.o["aircraft_id"], "pilot_id": self.o["pilot_id"], "block_ids": ["block-1"], "bvlos": True,
            "items": [{"day": str(tomorrow), "slot": 1}]}).json()
        b1.ok("POST", "/v1/scheduling/runs", self.head)
        req = b1.ok("GET", f"/v1/scheduling/requests/{req['id']}", self.o["customer"]).json()
        booked = req["items"][0].get("flight_id")
        F = self.fly("F khối 1 HTTPS", "https", ["block-1"], along(4, 13))
        G = self.fly("G khối 1 MQTT", "mqtt", ["block-1"], along(9, 1))
        H = self.fly("H khối 2 MAVLink", "mavlink", ["block-2"], along(17, 27))
        I = self.flight(["block-1"])                       # đã cho phép, chưa bay
        J = self.flight(["block-2"], start_in_min=90, clear=False)  # đã xếp lịch, chiều nay
        K = self.flight(["block-3"], start_in_min=30, clear=False)  # ngoài vùng nhiệm vụ
        fl = {F: "F", G: "G", H: "H"}
        self.airborne(list(fl))
        time.sleep(3)
        end = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)
        t0 = time.time()
        r = b1.call("POST", "/v1/missions", self.head, json={
            "request_reference": f"CV-BCHQS/{self.tag}/AT02", "requesting_agency": "Bộ Chỉ huy quân sự tỉnh (giả lập)",
            "block_ids": ["block-1", "block-2"], "ends_at": end.isoformat(), "note": "AT-02 trên bản sao số"})
        api_ms = round((time.time() - t0) * 1000, 1)
        assert r.status_code == 201, r.text
        m = r.json()
        wait(lambda: all(any(c["acked_at"] for c in self.commands(f)) for f in fl), 10)
        wait(lambda: all(any(c["executing_at"] for c in self.commands(f)) for f in fl), 40, 0.5)
        cancelled = {c["flight_id"] for c in m["cancelled_flights"]}
        expect_cancel = {I, J} | ({booked} if booked else set())
        states = {"I (đã cho phép)": self.state(I), "J (đã xếp, chiều nay)": self.state(J), "K (khối 3)": self.state(K)}
        if booked:
            states["lịch ngày mai (kỳ xếp lịch)"] = self.state(booked)
        req2 = b1.ok("GET", f"/v1/scheduling/requests/{req['id']}", self.o["customer"]).json()
        notes = b1.ok("GET", "/v1/notifications", self.o["customer"]).json()["items"]
        # Kỳ xếp lịch sau khi nhiệm vụ kích hoạt: không xếp vào vùng nhiệm vụ.
        req3 = b1.ok("POST", "/v1/scheduling/requests", self.o["customer"], json={
            "aircraft_id": self.o["aircraft_id"], "pilot_id": self.o["pilot_id"], "block_ids": ["block-1"], "bvlos": True,
            "items": [{"day": str(tomorrow), "slot": 2}]}).json()
        b1.ok("POST", "/v1/scheduling/runs", self.head)
        req3 = b1.ok("GET", f"/v1/scheduling/requests/{req3['id']}", self.o["customer"]).json()
        clear_try = b1.call("POST", f"/v1/flights/{K}/takeoff-clearance", self.dso, json={**CHECK, "confirm": True})
        landed = wait(lambda: all(not self.links[f][0].armed for f in fl), 120, 1)
        time.sleep(12)
        reports = [self.cmd_report(c) for f in fl for c in self.commands(f)]
        inc = [x for x in b1.ok("GET", "/v1/incidents", self.reg).json()["items"] if m["ref"] in x["title"]]
        lift_try = self.lift(m["stop_order_ids"][0])
        ended = b1.call("POST", f"/v1/missions/{m['id']}/end", self.head, json={
            "reference": f"BCT-AT5-{self.tag}-KT", "confirmed_by": "Ban công tác liên ngành (giả lập)"})
        stops_after = [self.b1.ok("GET", f"/v1/stops/{s}", self.aud).json()["state"] for s in m["stop_order_ids"]]
        mission_audit = self.audit_for(m["id"])
        ok = (expect_cancel <= cancelled and K not in cancelled and states["K (khối 3)"] == "scheduled"
              and all(rp["kind"] == "LAND" and rp["ack_s"] is not None and rp["ack_s"] <= ACK_LIMIT_S
                      and rp["to_vehicle_s"] is not None and rp["to_vehicle_s"] <= ACK_LIMIT_S
                      and rp["executing_s"] is not None and rp["executing_s"] <= EXEC_LIMIT_S for rp in reports)
              and {rp["flight_id"] for rp in reports} == set(fl) and bool(landed)
              and req2["items"][0]["status"] == "cancelled" and req2.get("rebook_right_until") is not None
              and any(n["kind"] == "mission_cancelled" for n in notes)
              and req3["items"][0]["status"] != "scheduled" and lift_try == 409 and ended.status_code == 200
              and all(s == "lifted" for s in stops_after) and "control.mission.activate" in mission_audit)
        return {"mission": {"ref": m["ref"], "api_ms": api_ms, "blocks": m["block_ids"], "stop_orders": len(m["stop_order_ids"])},
                "cancelled_flights": m["cancelled_flights"], "expected_cancelled": sorted(expect_cancel),
                "flight_states": states, "commands": reports, "all_landed": bool(landed),
                "request_after_mission": {"status": req2["items"][0]["status"], "reason": req2["items"][0].get("last_reason"),
                                          "rebook_right_until": req2.get("rebook_right_until")},
                "customer_notified": any(n["kind"] == "mission_cancelled" for n in notes),
                "new_request_during_mission": {"status": req3["items"][0]["status"], "reason": req3["items"][0].get("last_reason")},
                "clearance_outside_mission_block3": {"http": clear_try.status_code},
                "incident": inc[0]["ref"] if inc else None, "lift_mission_stop_directly_http": lift_try,
                "end_mission_http": ended.status_code, "stops_after_end": stops_after, "mission_audit": mission_audit, "pass": ok}


def markdown(r: dict) -> str:
    L = [f"# Nghiệm thu bước 5 trên bản sao số: AT-08, AT-07, AT-02", "",
         f"Chạy {r['run']['started_at'][:19]} → {r['run']['finished_at'][:19]} (UTC) trên `{r['run']['base']}`, CSDL mới. "
         "Sinh bởi `tools/at_step5_twin.py`; số liệu đầy đủ trong tệp .json cùng tên.", "",
         "| Hạng mục | Tiêu chí | Kết quả |", "|---|---|---|",
         f"| AT-08 thang dừng 3 cấp | Lệnh mỗi cấp tới đúng phương tiện, có nhật ký | {'Đạt' if r['at08']['pass'] else 'Không đạt'} |",
         f"| AT-07 vượt rào địa lý | Cảnh báo rồi hạ cánh; vượt ranh ≤{OVERSHOOT_LIMIT_M:.0f} m | {'Đạt' if r['at07']['pass'] else 'Không đạt'} |",
         f"| AT-02 nhiệm vụ an ninh – quốc phòng | Mọi lịch bị huỷ; mọi phương tiện đang bay nhận lệnh hạ cánh ≤{ACK_LIMIT_S:.0f} s, "
         f"bắt đầu hạ ≤{EXEC_LIMIT_S:.0f} s | {'Đạt' if r['at02']['pass'] else 'Không đạt'} |", ""]
    L += ["## AT-08 thang dừng", "", "| Cấp | Lệnh | Phạm vi | Phương tiện nhận (B1) | Phương tiện nhận sai | Rút cho phép | "
          "Tới phương tiện (s) | Xác nhận (s) | Bắt đầu thi hành (s) | Nhật ký | Kết quả |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for x in r["at08"]["levels"]:
        cs = x["commands"]
        f = lambda k: ", ".join(f"{c[k]:.2f}" if c[k] is not None else "–" for c in cs)  # noqa: E731
        got = ", ".join(f"{c['vehicle'].split()[0]} ({c['ack_channel']})" for c in cs)
        L.append(f"| {x['level']} | {x['action']} | {x['scope'] if x['level'] != 1 else 'phương tiện A'} | {got} | "
                 f"{', '.join(x['wrong_flights'] + x['vehicle_wrong']) or 'không'} | {len(x['suspended'])} | {f('to_vehicle_s')} | {f('ack_s')} | "
                 f"{f('executing_s')} | lệnh dừng + {len(x['command_audit'])} lệnh | {'Đạt' if x['pass'] else 'Không đạt'} |")
    a8 = r["at08"]
    L += ["", f"Sau cấp 3 mọi phương tiện đã hạ cánh: {'có' if a8['all_landed'] else 'không'}; trạng thái chuyến: "
          + ", ".join(f"{k} {v}" for k, v in a8["flight_states_end"].items()) + f". Chuyến E đã cho phép chưa bay: "
          f"{a8['E_state_after_stops']} khi dừng, {a8['E_state_after_lift']} sau khi gỡ dừng có xác nhận (phải cho phép lại).", ""]
    L += ["## AT-07 vượt rào địa lý", "", "| Trường hợp | Cảnh báo trước (s) | Lệnh B1 | Mẫu vượt ranh → lệnh tới phương tiện (s) | "
          "Vượt ranh tối đa: quỹ đạo / telemetry (m) | Kết quả |", "|---|---|---|---|---|---|"]
    for c in r["at07"]["cases"]:
        L.append(f"| {c['case']} | {c['warn_lead_s']} | {c['geofence_commands']} × {c['command']} | {c['breach_to_vehicle_s']} | "
                 f"{c['max_outside_true_m']} / {c['max_outside_stored_m']} | "
                 f"{('Đạt' if c['pass'] else 'Không đạt') if c['counted'] else 'tham khảo'} |")
    vm = r["at07"]["vehicle_model"]
    L += ["", f"Mô hình phương tiện: hãm ngang {vm['brake_ms2']} m/s², hạ {vm['descent_ms']} m/s, trạm điều khiển chuyển lệnh sau "
          f"{vm['react_s']} s. Đây là giả định của bản sao số; quãng vượt ranh chủ yếu do quãng hãm (v²/2a), phần của B1 là thời gian "
          "từ mẫu vượt ranh đến lúc phương tiện nhận lệnh.", ""]
    a2 = r["at02"]
    L += ["## AT-02 nhiệm vụ an ninh – quốc phòng", "",
          f"Nhiệm vụ {a2['mission']['ref']} ở {', '.join(a2['mission']['blocks'])}, kích hoạt trong {a2['mission']['api_ms']} ms, "
          f"{a2['mission']['stop_orders']} lệnh dừng khối.", "",
          "| Phương tiện | Kênh | Tới phương tiện (s) | Xác nhận (s) | Bắt đầu hạ (s) | Hạ cánh xong (s) |", "|---|---|---|---|---|---|"]
    for c in a2["commands"]:
        L.append(f"| {c['vehicle']} | {c['ack_channel']} | {c['to_vehicle_s']} | {c['ack_s']} | {c['executing_s']} | {c['completed_s']} |")
    L += ["", "Lịch: " + ", ".join(f"{k} → {v}" for k, v in a2["flight_states"].items()) + ".",
          f"Yêu cầu bay ngày mai: {a2['request_after_mission']['status']} ({a2['request_after_mission']['reason']}), quyền đặt lại đến "
          f"{a2['request_after_mission']['rebook_right_until']}; khách được báo: {'có' if a2['customer_notified'] else 'không'}.",
          f"Yêu cầu mới trong lúc nhiệm vụ: {a2['new_request_during_mission']['status']} ({a2['new_request_during_mission']['reason']}).",
          f"Gỡ riêng lệnh dừng của nhiệm vụ: HTTP {a2['lift_mission_stop_directly_http']}; kết thúc nhiệm vụ có xác nhận: HTTP "
          f"{a2['end_mission_http']}, lệnh dừng sau đó: {', '.join(a2['stops_after_end'])}. Báo cáo sự cố tự nháp: {a2['incident']}.", "",
          f"Chuỗi nhật ký kiểm toán: `{r['audit_chain']}`", ""]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8011")
    ap.add_argument("--mqtt", default="localhost:1883")
    ap.add_argument("--mavlink", default="127.0.0.1:14560")
    ap.add_argument("--out", default="docs/acceptance/step5")
    ap.add_argument("--only", default="at08,at07,at02")
    a = ap.parse_args()
    t_start = dt.datetime.now(dt.timezone.utc)
    run = Run(a)
    run.setup()
    res = {}
    for k in a.only.split(","):
        res[k] = getattr(run, k)()
    run.fleet.close()
    audit = subprocess.run([sys.executable, "-m", "b1.admin", "verify-audit"], cwd=ROOT, env={**os.environ}, capture_output=True, text=True)
    result = {"run": {"started_at": t_start.isoformat(), "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(), "base": a.base},
              **res, "links": {v.name: {"channel": l.channel, **l.stats} for v, l in run.links.values()},
              "audit_chain": audit.stdout.strip()[-300:]}
    out = ROOT / a.out
    out.with_suffix(".json").write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    if set(res) == {"at08", "at07", "at02"}:
        out.with_suffix(".md").write_text(markdown(result), encoding="utf-8")
    print(json.dumps({k: v["pass"] for k, v in res.items()}, ensure_ascii=False))
    return 0 if all(v["pass"] for v in res.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
