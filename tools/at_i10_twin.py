"""Thử kênh lệnh qua thiết bị Network Remote ID (I-10, giao thức tạm) trên bản sao số, qua API của một B1 đang chạy.

Dùng phần chuẩn bị của tools/at_step5_twin.py. Ba phần:

1. Kênh lệnh của khách hỏng: phương tiện A vẫn gửi telemetry I-07 qua HTTPS nhưng trạm của khách không nhận lệnh; A có thiết bị
   cấu hình giám hộ. Dừng thiết bị (cấp 1, LAND): lệnh phải tới A qua thiết bị, xác nhận ≤5 s, B1 thấy A hạ qua telemetry.
2. Hai kênh cùng chạy: phương tiện B có trạm của khách đầy đủ và thiết bị. Dừng thiết bị (HOLD): lệnh tới qua cả hai kênh,
   B1 ghi kênh xác nhận trước, phương tiện chỉ thi hành một lần.
3. Phía thiết bị (nửa đầu AT-14), trên bản tin của lệnh hạ cánh B lúc kết thúc: thiết bị từ chối bản tin gửi lại (seq cũ), bản tin của thiết bị khác, bản tin ký bằng khoá
   không phải của B1, bản tin quá hạn; B1 từ chối yêu cầu thiết bị gửi lại (jti) và thiết bị của phương tiện khác xác nhận hộ.

    source env5.sh && uvicorn --factory b1.app:create_app --port 8011
    python tools/at_i10_twin.py --base http://localhost:8011
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import sys
import time
import uuid

import jwt
from cryptography.hazmat.primitives.asymmetric import ec

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.at_step5_twin import ACK_LIMIT_S, EXEC_LIMIT_S, Run, along, log, ts, wait  # noqa: E402
from twin.netrid import DeviceKey, NetridLink  # noqa: E402
from twin.vehicle import HttpsLink, Vehicle  # noqa: E402


class I10(Run):
    def device(self, fid: str, profile: str = "guardian") -> NetridLink:
        v = self.links[fid][0]
        dev = DeviceKey(f"NRID-{self.tag}-{v.name[0]}", v.uas_id)
        dev.load_jwks(self.b1.c.get("/v1/signing-keys").json())
        self.b1.ok("POST", "/v1/netrid/devices", self.head, json={"device_id": dev.device_id, "uas_id": v.uas_id, "profile": profile,
                                                                  "public_jwk": dev.public_jwk, "note": "bản sao số"})
        link = NetridLink(v, self.a.base, dev)
        self.fleet.attach(v, link)
        return link

    def fly_gcs(self, name: str, blocks: list[str], route, commands: bool) -> str:
        uas = f"SIM10{uuid.uuid4().hex[:6].upper()}"
        fid = self.flight(blocks, uas)
        v = Vehicle(fid, uas, route, speed=12.0, alt=100.0, name=name)
        link = HttpsLink(v, self.a.base, self.cust_tok, self.jwks, commands=commands)
        self.fleet.add(v, link)
        self.links[fid] = (v, link)
        return fid

    def first_received(self, fid: str, cid: str) -> dict | None:
        return next((e for e in self.links[fid][0].events if e["event"] == "received" and e["command_id"] == cid), None)

    def run(self) -> dict:
        A = self.fly_gcs("A kênh lệnh của khách hỏng", ["block-1"], along(3, 13), commands=False)
        B = self.fly_gcs("B hai kênh", ["block-2"], along(18, 28), commands=True)
        devA, devB = self.device(A), self.device(B)
        ok_air = self.airborne([A, B])
        ok_online = bool(wait(lambda: all(d["online"] for d in self.b1.ok("GET", "/v1/netrid/devices", self.aud).json()["items"]
                                          if d["device_id"] in (devA.dev.device_id, devB.dev.device_id)), 10, 0.5))
        time.sleep(2)
        # 1. Kênh của khách hỏng
        sA = self.stop({"level": 1, "action": "LAND", "reason": "I-10: kênh lệnh của khách hỏng", "flight_id": A})
        cidA = sA["command_ids"][0]
        wait(lambda: self.b1.ok("GET", f"/v1/commands/{cidA}", self.aud).json()["state"] == "completed", 90, 1)
        wait(lambda: self.state(A) != "airborne", 20, 1)
        cA = self.b1.ok("GET", f"/v1/commands/{cidA}", self.aud).json()
        rA = self.first_received(A, cidA)
        part1 = {"command": self.cmd_report(cA), "received_via": rA and rA["channel"],
                 "to_vehicle_s": rA and round(rA["t"] - ts(cA["issued_at"]), 3), "flight_state": self.state(A),
                 "ack_actor": [x["actor_label"] for x in self.b1.ok("GET", "/v1/audit", self.aud, params={
                     "target_id": cidA, "action": "control.command.ack"}).json()["items"]]}
        part1["pass"] = bool(rA and rA["channel"] == "netrid" and cA["ack_channel"] == "netrid" and cA["latency_s"]["ack"] is not None
                             and cA["latency_s"]["ack"] <= ACK_LIMIT_S and cA["latency_s"]["executing"] is not None
                             and cA["latency_s"]["executing"] <= EXEC_LIMIT_S and cA["state"] == "completed")
        # 2. Hai kênh
        sB = self.stop({"level": 1, "action": "HOLD", "reason": "I-10: hai kênh song song", "flight_id": B})
        cidB = sB["command_ids"][0]
        wait(lambda: len({s["channel"] for s in self.b1.ok("GET", f"/v1/commands/{cidB}", self.aud).json()["sends"]}) >= 2, 15, 0.5)
        time.sleep(3)
        cB = self.b1.ok("GET", f"/v1/commands/{cidB}", self.aud).json()
        vB = self.links[B][0]
        evB = [e for e in vB.events if e.get("command_id") == cidB]
        rB = self.first_received(B, cidB)
        part2 = {"command": self.cmd_report(cB), "received_via": rB and rB["channel"],
                 "duplicates_ignored": [e["channel"] for e in evB if e["event"] == "duplicate"],
                 "executed_times": sum(1 for e in evB if e["event"] == "received"), "vehicle_mode": vB.mode}
        part2["pass"] = bool(rB and {"https", "netrid"} <= set(part2["command"]["sends"]) and part2["executed_times"] == 1
                             and cB["ack_channel"] in ("https", "netrid") and cB["latency_s"]["ack"] <= ACK_LIMIT_S
                             and vB.mode == "LOITER")
        # 3. Phía thiết bị và B1 từ chối
        part3 = self.at14(devA, devB, cidA, B)
        self.fleet.close()
        res = {"vehicles_airborne": ok_air, "devices_online": ok_online, "customer_channel_down": part1, "both_channels": part2,
               "rejections": part3, "devices": self.b1.ok("GET", "/v1/netrid/devices", self.aud).json()["items"],
               "links": {v.name: {"channel": lk.channel, **lk.stats} for v, lk in self.links.values()},
               "netrid_links": {"A": devA.stats, "B": devB.stats}}
        res["pass"] = bool(ok_air and ok_online and part1["pass"] and part2["pass"] and part3["pass"])
        return res

    def at14(self, devA: NetridLink, devB: NetridLink, cidA: str, B: str) -> dict:
        a, b = devA.dev, devB.dev
        # Lệnh HOLD của B đã xong; hạ cánh B và lấy ngay một bản tin mới cho thiết bị B, dùng cho mọi thử phía thiết bị.
        self.stop({"level": 1, "action": "LAND", "reason": "I-10: kết thúc, lấy bản tin cho thử từ chối", "flight_id": B})
        path = f"/netrid/v1/devices/{b.device_id}/interventions"
        fresh = self.b1.c.get(path, headers={"Authorization": b.auth("GET", path)}).json()["items"][-1]
        out = {"fresh_envelope_accepted": b.check(fresh)[1] is None}
        out["replay_old_envelope"] = b.check(fresh)[1]
        out["envelope_for_other_device"] = a.check(fresh)[1]
        claims = {**jwt.decode(fresh["envelope"], options={"verify_signature": False}), "seq": b.last_seq + 100}
        forged = jwt.encode(claims, ec.generate_private_key(ec.SECP256R1()), algorithm="ES256",
                            headers={"kid": jwt.get_unverified_header(fresh["envelope"])["kid"]})
        out["forged_key"] = b.check({**fresh, "envelope": forged})[1]
        lag = claims["exp"] - time.time()
        log(f"chờ bản tin quá hạn ({max(0, lag) + 1:.0f} s)")
        time.sleep(max(0.0, lag) + 1.5)
        saved, b.last_seq = b.last_seq, 0  # bỏ kiểm seq để thấy đúng lý do quá hạn
        out["expired_envelope"] = b.check(fresh)[1]
        b.last_seq = max(b.last_seq, saved)
        # B1 phía nhận: yêu cầu gửi lại, thiết bị của phương tiện khác xác nhận hộ
        path = f"/netrid/v1/devices/{a.device_id}/heartbeat"
        body = json.dumps({"ready": True}).encode()
        h = {"Authorization": a.auth("POST", path, body), "Content-Type": "application/json"}
        first = self.b1.c.post(path, headers=h, content=body).status_code
        out["request_replay_http"] = [first, self.b1.c.post(path, headers=h, content=body).status_code]
        p2 = f"/netrid/v1/devices/{b.device_id}/interventions/{cidA}/ack"
        body2 = json.dumps({"result": "accepted"}).encode()
        out["other_vehicle_device_ack_http"] = self.b1.c.post(p2, headers={"Authorization": b.auth("POST", p2, body2),
                                                                           "Content-Type": "application/json"}, content=body2).status_code
        out["pass"] = bool(out["fresh_envelope_accepted"] and out["replay_old_envelope"] and "seq" in out["replay_old_envelope"]
                           and out["envelope_for_other_device"] and "thiết bị này" in out["envelope_for_other_device"]
                           and out["forged_key"] and "chữ ký" in out["forged_key"]
                           and out["expired_envelope"] and "quá hạn" in out["expired_envelope"]
                           and out["request_replay_http"] == [200, 401] and out["other_vehicle_device_ack_http"] == 404)
        return out


def markdown(r: dict) -> str:
    p1, p2, p3 = r["customer_channel_down"], r["both_channels"], r["rejections"]
    ok = lambda x: "Đạt" if x else "Không đạt"  # noqa: E731
    c1, c2 = p1["command"], p2["command"]
    return "\n".join([
        "# Kênh lệnh qua thiết bị Network Remote ID (I-10, giao thức tạm) trên bản sao số", "",
        f"Chạy {r['run']['started_at'][:19]} → {r['run']['finished_at'][:19]} (UTC) trên `{r['run']['base']}`. Sinh bởi "
        "`tools/at_i10_twin.py`; số liệu đầy đủ trong `i10.json`. Phụ lục 07 chưa công bố nên giao thức là của B1, xem "
        "`api/i10-netrid-device.openapi.yaml`.", "",
        "| Phần | Tiêu chí | Kết quả |", "|---|---|---|",
        f"| Kênh lệnh của khách hỏng | Lệnh LAND tới phương tiện qua thiết bị, xác nhận ≤{ACK_LIMIT_S:.0f} s, B1 thấy hạ qua telemetry | "
        f"{ok(p1['pass'])} |",
        f"| Hai kênh cùng chạy | Lệnh đi cả I-07 và I-10, ghi kênh xác nhận trước, phương tiện thi hành một lần | {ok(p2['pass'])} |",
        f"| Từ chối (nửa đầu AT-14) | Thiết bị bỏ bản tin gửi lại, của thiết bị khác, khoá lạ, quá hạn; B1 bỏ yêu cầu gửi lại và "
        f"xác nhận hộ | {ok(p3['pass'])} |", "",
        "## Kênh lệnh của khách hỏng", "",
        f"Phương tiện A gửi telemetry qua HTTPS nhưng trạm của khách không nhận lệnh. Lệnh {c1['kind']} tới phương tiện qua "
        f"`{p1['received_via']}` sau {p1['to_vehicle_s']} s; xác nhận qua `{c1['ack_channel']}` sau {c1['ack_s']} s; bắt đầu hạ "
        f"{c1['executing_s']} s; hạ cánh xong {c1['completed_s']} s; trạng thái lệnh `{c1['state']}`, chuyến `{p1['flight_state']}`. "
        f"Nhật ký xác nhận: {', '.join(p1['ack_actor'])}.", "",
        "## Hai kênh cùng chạy", "",
        f"Phương tiện B có trạm của khách đầy đủ và thiết bị. Lệnh {c2['kind']} gửi qua {', '.join(sorted(set(c2['sends'])))}; tới "
        f"phương tiện trước qua `{p2['received_via']}`; B1 ghi xác nhận qua `{c2['ack_channel']}` sau {c2['ack_s']} s; bản thứ hai bị "
        f"bỏ qua ({', '.join(p2['duplicates_ignored']) or 'chưa tới'}); thi hành {p2['executed_times']} lần, chế độ `{p2['vehicle_mode']}`.",
        "", "## Từ chối", "",
        "| Thử | Kết quả |", "|---|---|",
        f"| Bản tin mới, đúng thiết bị | {'nhận' if p3['fresh_envelope_accepted'] else 'từ chối'} |",
        f"| Thiết bị nhận lại bản tin cũ | {p3['replay_old_envelope']} |",
        f"| Thiết bị A nhận bản tin của thiết bị B | {p3['envelope_for_other_device']} |",
        f"| Bản tin ký bằng khoá không phải của B1 | {p3['forged_key']} |",
        f"| Bản tin quá 30 giây | {p3['expired_envelope']} |",
        f"| Gửi lại nguyên yêu cầu của thiết bị tới B1 | HTTP {p3['request_replay_http'][0]} rồi {p3['request_replay_http'][1]} |",
        f"| Thiết bị của B xác nhận lệnh của A | HTTP {p3['other_vehicle_device_ack_http']} |", ""])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8011")
    ap.add_argument("--mqtt", default="localhost:1883")
    ap.add_argument("--mavlink", default="127.0.0.1:14560")
    ap.add_argument("--out", default="docs/acceptance/i10")
    a = ap.parse_args()
    t0 = dt.datetime.now(dt.timezone.utc)
    run = I10(a)
    run.setup()
    res = run.run()
    res = {"run": {"started_at": t0.isoformat(), "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(), "base": a.base}, **res}
    out = ROOT / a.out
    out.with_suffix(".json").write_text(json.dumps(res, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    out.with_suffix(".md").write_text(markdown(res), encoding="utf-8")
    print(json.dumps({k: res[k]["pass"] for k in ("customer_channel_down", "both_channels", "rejections")} | {"pass": res["pass"]},
                     ensure_ascii=False))
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
