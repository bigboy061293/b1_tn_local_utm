"""Bước 6 trên bản sao số qua API của một B1 đang chạy: phát lại, gói hồ sơ, trích xuất (AT-11), tài khoản chỉ đọc (AT-12).

Dùng phần chuẩn bị của tools/at_step5_twin.py.

Phát lại (AT-11 "phát lại ≤60 giây"): một chuyến 30 phút ở 10 Hz (18.000 mẫu, có đoạn đường truyền điều khiển suy giảm,
một khoảng mất dữ liệu 20 giây, đổi chế độ, pin giảm) gửi bù vào B1, rồi vài mẫu trực tiếp cho chuyến cất cánh, hạ cánh.
B1 tự lập gói sau hạ cánh. Đo: thời gian từ lúc hạ cánh tới khi có gói, thời gian mở phát lại qua API (lần đầu, chưa có
trong bộ nhớ) và trên trình duyệt (tools/at_step6_ui.js), số khung, gói đúng mã băm.

Trích xuất (AT-11 "tự động làm mờ; xuất đủ định dạng"): cơ quan quản lý trích xuất gói, B1 tự làm mờ; Kiểm toán nhận bản đầy đủ;
đủ CSV, Parquet, GeoJSON, KML, JSON, PDF; mã băm, chữ ký.

Tài khoản chỉ đọc (AT-12): khi chuyến đang bay, cơ quan quản lý đọc vị trí, vận tốc, quỹ đạo dự kiến qua I-03; thử mọi thao tác
ghi trong hợp đồng OpenAPI của B1 bằng tài khoản cơ quan quản lý và Kiểm toán (phải bị từ chối); mở các màn hình vận hành
(tools/at_step6_readonly_ui.js).

    B1_RECORDS_SETTLE_S=5 ... uvicorn --factory b1.app:create_app --port 8011
    python tools/at_step6_twin.py --base http://localhost:8011
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import pathlib
import io
import subprocess
import sys
import time
import uuid
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.at_step4_twin import token  # noqa: E402
from tools.at_step5_twin import Run, log, pt, wait  # noqa: E402
from twin import sim  # noqa: E402
from twin.sim import iso_ms  # noqa: E402

OPEN_LIMIT_S = 60.0


def synthetic(fid: str, uas: str, t_end: float, minutes: float = 30.0, hz: float = 10.0) -> list[dict]:
    """Chuyến qua lại trong khối 1 (Km 2–12) ở 12 m/s, cao 100 m. Phút 10–12: đường truyền suy giảm; phút 20: mất 20 giây
    dữ liệu; phút 25: chuyển LOITER 30 giây; pin từ 95% giảm dần."""
    n = int(minutes * 60 * hz)
    t0 = t_end - minutes * 60
    out = []
    for i in range(n):
        t = t0 + i / hz
        el = t - t0
        if 1200 <= el < 1220:
            continue
        loiter = 1500 <= el < 1530
        s = 12.0 * min(el, 1500) + (12.0 * (el - 1530) if el >= 1530 else 0.0)
        leg = 10_000.0
        k = (s % (2 * leg))
        km = 2.0 + (k if k < leg else 2 * leg - k) / 1000.0
        heading_fwd = k < leg
        x, y = pt(km)
        lon, lat = sim.TO_WGS(x, y)
        x2, y2 = pt(km + 0.01)
        hd = (math.degrees(math.atan2(x2 - x, y2 - y)) + (0 if heading_fwd else 180)) % 360
        degr = 600 <= el < 720
        q = 95.0 - (40.0 * math.sin(math.pi * (el - 600) / 120) if degr else 0.0)
        out.append({"flightId": fid, "uasId": uas, "timeSource": iso_ms(dt.datetime.fromtimestamp(t, dt.timezone.utc)),
                    "position": {"lat": round(float(lat), 7), "lon": round(float(lon), 7)},
                    "altitude": {"value": 100.0 + 2.0 * math.sin(el / 30), "reference": "AGL"},
                    "velocity": {"groundSpeed": 0.3 if loiter else 12.0, "verticalSpeed": 0.0, "track": round(hd, 1)},
                    "gnss": {"fixType": "3d", "satellites": 16, "hdop": 0.8},
                    "energy": {"batteryPercent": round(95.0 - 50.0 * el / (minutes * 60), 1), "voltage": 46.5},
                    "flightMode": {"mode": "LOITER" if loiter else "AUTO", "autonomy": "automatic"}, "armed": True, "safetyFlags": [],
                    "c2Link": {"state": "degraded" if degr and q < 70 else "ok", "rssiDbm": round(-60 - (95 - q) * 0.8, 1),
                               "linkQualityPercent": round(q, 1)}})
    return out


class Step6(Run):
    def report(self, fid: str, record_id: str) -> dict:
        """Báo cáo kết quả bay thử: nháp tự lập ≤1 giờ sau hạ cánh, Trưởng bộ phận viết, ký trên màn hình, PDF đúng mã băm."""
        log("báo cáo kết quả bay thử")
        items = wait(lambda: self.b1.ok("GET", "/v1/reports", self.aud, params={"flight_id": fid}).json()["items"], 30, 1)
        r = self.b1.ok("GET", f"/v1/reports/{items[0]['id']}", self.aud).json()
        dev = ROOT / ".dev"
        (dev / "at6-head.tok").write_text(token(self.head))
        ui = subprocess.run(["node", "tools/at_step6_report_ui.js", self.a.base, str(dev / "at6-head.tok"), str(ROOT / self.a.img), r["id"]],
                            cwd=ROOT, capture_output=True, text=True, timeout=300)
        try:
            u = json.loads(ui.stdout.strip().splitlines()[-1])
        except Exception:  # noqa: BLE001
            u = {"error": (ui.stderr or ui.stdout)[-800:]}
        s = self.b1.ok("GET", f"/v1/reports/{r['id']}", self.aud).json()
        pdf = self.b1.call("GET", f"/v1/reports/{r['id']}/pdf", self.aud)
        c = r["content"]
        res = {"report_id": r["id"], "record_id": r["record_id"], "same_record": r["record_id"] == record_id,
               "draft_after_landing_s": r["draft_after_landing_s"], "due_at": r["due_at"], "groups": len(r["groups"]),
               "limitations": len(c["limitations"]["statements"]), "state": s["state"], "signed_by": s["signed_by_label"],
               "signed_after_landing_s": s["signed_after_landing_s"], "pdf_sha256": s["pdf_sha256"],
               "pdf_sha256_ok": pdf.status_code == 200 and hashlib.sha256(pdf.content).hexdigest() == s["pdf_sha256"],
               "summary": {"airborne_s": c["flight"].get("airborne_s"), "distance_km": c["flight"].get("distance_km"),
                           "share_in_normal_pct": c["conformance"].get("share_in_normal_pct"), "c2_degraded_s": c["c2"].get("degraded_s"),
                           "c2_lost_events": c["c2"].get("lost_events"), "gaps_over_2s": c["data_quality"].get("gaps_over_2s"),
                           "commands": len(c["events"]["commands"]), "alerts": c["events"]["alerts"]},
               "ui": u}
        res["pass"] = bool(res["same_record"] and r["draft_after_landing_s"] is not None and r["draft_after_landing_s"] <= 3600
                           and res["groups"] == 11 and res["limitations"] >= 3 and s["state"] == "signed" and res["pdf_sha256_ok"]
                           and all(x["ok"] for x in u.get("steps", [{"ok": False}])) and not u.get("page_errors"))
        return res

    def oversight(self, fid: str) -> dict:
        """I-03 khi chuyến đang bay, bằng tài khoản cơ quan quản lý."""
        t = time.perf_counter()
        snap = self.b1.ok("GET", "/oversight/v1/snapshot", self.reg).json()
        ms = round((time.perf_counter() - t) * 1000, 1)
        me = next((x for x in snap["flights"] if x["flight_id"] == fid), None)
        gj = self.b1.ok("GET", "/oversight/v1/snapshot.geojson", self.reg).json()
        fl = self.b1.ok("GET", "/oversight/v1/flights", self.reg,
                        params={"from": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).isoformat()}).json()["items"]
        pos = (me or {}).get("position") or {}
        res = {"snapshot_ms": ms, "found": me is not None, "state": (me or {}).get("state"), "age_s": pos.get("age_s"),
               "altitude": pos.get("altitude"), "velocity": (me or {}).get("velocity"),
               "projection": len(((me or {}).get("intent") or {}).get("projection") or []),
               "volumes": [v["block_id"] for v in ((me or {}).get("intent") or {}).get("volumes", [])],
               "blocks_active": sorted(b["id"] for b in snap["blocks"] if b["status"] == "active"),
               "geojson_kinds": sorted({x["properties"]["kind"] for x in gj["features"]}),
               "scheduled_listed": any(x["flight_id"] == fid for x in fl), "scheduled_count": len(fl)}
        res["pass"] = bool(res["found"] and res["state"] == "airborne" and res["age_s"] is not None and res["age_s"] < 5
                           and res["altitude"] and res["altitude"].get("reference") and res["velocity"]
                           and res["velocity"].get("ground_speed") is not None and res["projection"] == 3 and res["volumes"]
                           and {"block", "flight", "projection"} <= set(res["geojson_kinds"]) and res["scheduled_listed"])
        return res

    def export(self, rec: dict) -> dict:
        """AT-11: trích xuất có mục đích; người không có quyền dữ liệu cá nhân nhận bản tự làm mờ; đủ định dạng."""
        log("trích xuất gói")
        out = {}
        for who, sub, purpose in (("regulator", self.reg, "authority_request"), ("auditor", self.aud, "audit")):
            r = self.b1.call("GET", f"/v1/records/{rec['id']}/export", sub, params={"purpose": purpose})
            z = zipfile.ZipFile(io.BytesIO(r.content))
            man = json.loads(z.read("manifest.json"))
            aud = json.loads(z.read("audit.json"))
            people = {a["actor_label"] for a in aud if not str(a["actor_label"]).startswith("system")}
            files_ok = all(hashlib.sha256(z.read(e["path"])).hexdigest() == e["sha256"] for e in man["files"])
            fmt = {"csv": z.read("telemetry.csv").count(b"\n") - 1, "parquet": z.read("telemetry.parquet")[:4] == b"PAR1",
                   "geojson": json.loads(z.read("track.geojson"))["type"] == "FeatureCollection",
                   "kml": b"<kml" in z.read("track.kml")[:300], "pdf": z.read("summary.pdf")[:4] == b"%PDF"}
            out[who] = {"status": r.status_code, "profile": man["profile"], "purpose": man["purpose"], "bytes": len(r.content),
                        "sha256_ok": hashlib.sha256(r.content).hexdigest() == r.headers.get("x-export-sha256"),
                        "derived_from_ok": man["derived_from"]["sha256"] == rec["sha256"], "files_ok": files_ok,
                        "redacted_fields": (man["redaction"] or {}).get("fields", 0), "people": sorted(people)[:5],
                        "people_all_aliased": bool(people) and all(x.startswith("ẩn-") for x in people), "formats": fmt}
        denied = self.b1.call("GET", f"/v1/records/{rec['id']}/export", self.reg, params={"purpose": "audit", "profile": "full"}).status_code
        no_purpose = self.b1.call("GET", f"/v1/records/{rec['id']}/export", self.reg).status_code
        raw = self.b1.call("GET", f"/v1/records/{rec['id']}/download", self.reg, params={"purpose": "audit"}).status_code
        cat = self.b1.ok("GET", "/v1/data/catalog", self.aud).json()
        dry = self.b1.ok("POST", "/v1/data/retention/run", self.head, json={"dry_run": True}).json()
        g, a = out["regulator"], out["auditor"]
        res = {**out, "full_denied_status": denied, "no_purpose_status": no_purpose, "raw_download_regulator_status": raw,
               "classes": [c["key"] for c in cat["classes"]], "retention_dry_run": {"skipped": dry["skipped_classes"], "purged": dry["purged"]}}
        res["pass"] = bool(g["status"] == 200 and g["profile"] == "redacted" and g["people_all_aliased"] and g["redacted_fields"] > 0
                           and a["profile"] == "full" and not a["people_all_aliased"] and all(x["sha256_ok"] and x["derived_from_ok"]
                                                                                             and x["files_ok"] for x in out.values())
                           and all(all(v for v in x["formats"].values()) for x in out.values())
                           and denied == 403 and no_purpose == 422 and raw == 403 and len(res["classes"]) == 3)
        return res

    def readonly(self, record_id: str, report_id: str) -> dict:
        """AT-12: mọi thao tác ghi trong hợp đồng OpenAPI bị từ chối với cơ quan quản lý và Kiểm toán; màn hình không có nút thao tác."""
        log("tài khoản chỉ đọc")
        spec = self.b1.c.get("/openapi.json").json()
        ops = [(m.upper(), path) for path, item in spec["paths"].items() for m in item if m in ("post", "put", "patch", "delete")]
        sweep = {}
        for who, sub in (("regulator", self.reg), ("auditor", self.aud)):
            codes, wrong = {}, []
            for m, path in ops:
                url = path
                while "{" in url:
                    a, b = url.index("{"), url.index("}")
                    name = url[a + 1:b]
                    url = url[:a] + (str(uuid.uuid4()) if "id" in name else "block-1") + url[b + 1:]
                c = self.b1.call(m, url, sub, json={}).status_code
                codes[c] = codes.get(c, 0) + 1
                if c not in (401, 403):
                    wrong.append(f"{m} {path} → {c}")
            sweep[who] = {"operations": len(ops), "codes": codes, "not_denied": wrong}
        reads = {path: self.b1.call("GET", path, self.reg).status_code
                 for path in ("/oversight/v1/snapshot", "/oversight/v1/blocks", "/oversight/v1/flights", "/v1/records", "/v1/reports",
                              f"/v1/records/{record_id}/replay", f"/v1/reports/{report_id}", "/v1/data/catalog")}
        dev = ROOT / ".dev"
        (dev / "at6-reg.tok").write_text(token(self.reg))
        ui = subprocess.run(["node", "tools/at_step6_readonly_ui.js", self.a.base, str(dev / "at6-reg.tok"), str(ROOT / self.a.img),
                             record_id, report_id], cwd=ROOT, capture_output=True, text=True, timeout=300)
        try:
            u = json.loads(ui.stdout.strip().splitlines()[-1])
        except Exception:  # noqa: BLE001
            u = {"error": (ui.stderr or ui.stdout)[-800:]}
        res = {"live": self.oversight_live, "sweep": sweep, "reads": reads, "ui": u}
        res["pass"] = bool(self.oversight_live["pass"] and all(not x["not_denied"] and x["operations"] > 40 for x in sweep.values())
                           and all(c == 200 for c in reads.values())
                           and all(s["ok"] for s in u.get("steps", [{"ok": False}])) and not u.get("page_errors"))
        return res

    def replay(self) -> dict:
        log("phát lại: chuẩn bị chuyến 30 phút")
        uas = f"SIM6{self.tag.upper()}R"
        fid = self.flight(["block-1"], uas, start_in_min=0)
        h = {"Authorization": f"Bearer {self.cust_tok}"}
        # Lịch sử kết thúc khoảng 95 giây sau lúc bắt đầu gửi (gửi bù 200 mẫu/giây, tức 20 giây bay mỗi giây thật), để phần
        # trực tiếp nối liền và mọi sự kiện cùng một đồng hồ. Không gửi mẫu có giờ nguồn ở tương lai.
        hist = synthetic(fid, uas, time.time() + 95)
        t_bf = time.time()
        for i in range(0, len(hist), 200):
            t_last = dt.datetime.fromisoformat(hist[min(i + 199, len(hist) - 1)]["timeSource"].replace("Z", "+00:00")).timestamp()
            time.sleep(max(0.0, t_last + 0.5 - time.time()))
            for _ in range(20):
                r = self.b1.c.post(f"/telemetry/v1/flights/{fid}/backfill", headers=h, json={"samples": hist[i:i + 200]})
                if r.status_code == 202:
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError(f"gửi bù lỗi {r.status_code} {r.text[:300]}")
            time.sleep(1.0)  # B1 giới hạn gửi bù 200 mẫu/giây mỗi chuyến
        log(f"đã gửi bù {len(hist)} mẫu trong {time.time() - t_bf:.0f} s")
        # Trực tiếp: cất cánh ngay sau đoạn gửi bù, mất đường truyền một mẫu (cảnh báo), cán bộ dừng chuyến (LAND), hạ cánh.
        last = hist[-1]

        def live(armed: bool = True, **over) -> float:
            t = time.time() - 0.05  # giờ thật: lệnh dừng (giờ máy chủ) và mẫu (giờ nguồn) cùng trục
            x = {**last, "timeSource": iso_ms(dt.datetime.fromtimestamp(t, dt.timezone.utc)), "armed": armed, **over}
            if not armed:
                x.update(altitude={"value": 0.0, "reference": "AGL"}, velocity={"groundSpeed": 0.0, "verticalSpeed": 0.0, "track": 0.0})
            self.b1.c.post(f"/telemetry/v1/flights/{fid}/samples", headers=h, json={"samples": [x]}).raise_for_status()
            return t

        live()
        time.sleep(0.3)
        live()
        self.oversight_live = self.oversight(fid)
        live(c2Link={"state": "lost"})
        stop = self.stop({"level": 1, "action": "LAND", "reason": "AT-11: dừng để có sự kiện trong phát lại", "flight_id": fid})
        time.sleep(0.3)
        live(flightMode={"mode": "LAND", "autonomy": "automatic"}, velocity={"groundSpeed": 0.5, "verticalSpeed": -1.5, "track": 0})
        time.sleep(1.5)
        t_dis = live(armed=False)
        time.sleep(max(0.0, t_dis + 10.6 - time.time()))
        live(armed=False)
        n_live = 6  # cất cánh, mẫu thứ hai (đọc I-03), mất đường truyền, LAND, hai mẫu tắt động cơ
        landed = wait(lambda: self.state(fid) == "landed", 10, 0.5)
        t_landed = time.time()
        recs = wait(lambda: self.b1.ok("GET", f"/v1/flights/{fid}/records", self.aud).json()["items"], 180, 2)
        t_record = time.time()
        rec = recs[0]
        zipb = self.b1.ok("GET", f"/v1/records/{rec['id']}/download?purpose=audit", self.aud).content
        t = time.perf_counter()
        rp = self.b1.ok("GET", f"/v1/records/{rec['id']}/replay", self.aud).json()
        api_open_s = time.perf_counter() - t
        t = time.perf_counter()
        self.b1.ok("GET", f"/v1/records/{rec['id']}/replay", self.aud)
        api_warm_s = time.perf_counter() - t
        gaps = sum(rp["series"]["gap"])
        res = {"flight_id": fid, "record_id": rec["id"], "landed": bool(landed), "samples_sent": len(hist) + n_live, "stop": stop["ref"],
               "record_samples": rec["sample_count"], "record_after_landing_s": round(t_record - t_landed, 1),
               "sha256": rec["sha256"], "sha256_download_ok": hashlib.sha256(zipb).hexdigest() == rec["sha256"],
               "zip_bytes": len(zipb), "duration_s": rp["duration_s"], "frames": rp["n"], "rate_hz": rp["rate_hz"],
               "gap_frames": gaps, "events": len(rp["events"]), "api_open_cold_s": round(api_open_s, 3),
               "server_open_cold_ms": rp["open_ms"], "api_open_warm_s": round(api_warm_s, 3),
               "verify": self.b1.ok("GET", f"/v1/records/{rec['id']}/verify", self.aud).json()["ok"]}
        dev = ROOT / ".dev"
        dev.mkdir(exist_ok=True)
        (dev / "at6-aud.tok").write_text(token(self.aud))
        ui = subprocess.run(["node", "tools/at_step6_ui.js", self.a.base, str(dev / "at6-aud.tok"), str(ROOT / self.a.img), rec["id"]],
                            cwd=ROOT, capture_output=True, text=True, timeout=300)
        try:
            res["ui"] = json.loads(ui.stdout.strip().splitlines()[-1])
        except Exception:  # noqa: BLE001
            res["ui"] = {"error": (ui.stderr or ui.stdout)[-800:]}
        u = res["ui"]
        res["pass"] = bool(landed and res["record_samples"] == res["samples_sent"] and res["sha256_download_ok"] and res["verify"]
                           and res["rate_hz"] >= 10 and res["api_open_cold_s"] <= OPEN_LIMIT_S
                           and u.get("open_ms") is not None and u["open_ms"] / 1000 <= OPEN_LIMIT_S
                           and all(s["ok"] for s in u.get("steps", [{"ok": False}])) and not u.get("page_errors"))
        return res


def markdown(r: dict) -> str:
    p = r["replay"]
    u = p["ui"]
    ok = lambda x: "Đạt" if x else "Không đạt"  # noqa: E731
    L = ["# Nghiệm thu bước 6 trên bản sao số", "",
         f"Chạy {r['run']['started_at'][:19]} → {r['run']['finished_at'][:19]} (UTC) trên `{r['run']['base']}`, CSDL mới. Sinh bởi "
         "`tools/at_step6_twin.py`; số liệu đầy đủ trong tệp .json cùng tên.", "",
         "| Hạng mục | Tiêu chí | Kết quả |", "|---|---|---|",
         f"| AT-11 phát lại | Mở một chuyến ≤{OPEN_LIMIT_S:.0f} s; ≥10 Hz; đọc đúng gói có mã băm | {ok(p['pass'])} |",
         f"| AT-11 trích xuất | Tự động làm mờ; xuất đủ định dạng; mục đích bắt buộc; mã băm, chữ ký | {ok(r['export']['pass'])} |",
         f"| AT-12 tài khoản chỉ đọc | Xem được (I-03, màn hình), không sửa được (mọi thao tác ghi bị từ chối) | {ok(r['readonly']['pass'])} |",
         f"| F-10 báo cáo kết quả bay thử | Nháp ≤1 giờ sau hạ cánh, 11 nhóm, có giới hạn phép đo, ký, PDF đúng mã băm | {ok(r['report']['pass'])} |", "",
         "## Phát lại một chuyến 30 phút", "",
         f"Chuyến {p['duration_s'] / 60:.1f} phút, {p['samples_sent']} mẫu (10 Hz, có đoạn đường truyền suy giảm, khoảng mất dữ liệu "
         f"20 giây, LOITER 30 giây). B1 tự lập gói {p['record_after_landing_s']} s sau khi thấy hạ cánh: {p['record_samples']} mẫu, "
         f"{p['zip_bytes'] / 1e6:.1f} MB, SHA-256 `{p['sha256']}`; tải về đúng mã băm: {'có' if p['sha256_download_ok'] else 'không'}; "
         f"kiểm niêm phong: {'đạt' if p['verify'] else 'không đạt'}.", "",
         "| Đo | Giá trị |", "|---|---|",
         f"| Mở phát lại qua API, lần đầu (B1 đọc gói, kiểm mã băm, dựng dữ liệu) | {p['api_open_cold_s']} s (B1 dựng {p['server_open_cold_ms']} ms) |",
         f"| Mở lại (đã có trong bộ nhớ) | {p['api_open_warm_s']} s |",
         f"| Mở trên trình duyệt, tới khi vẽ khung đầu | {u.get('open_ms')} ms |",
         f"| Khung phát lại | {p['frames']} khung, {p['rate_hz']} Hz; {p['gap_frames']} khung trong khoảng mất dữ liệu được đánh dấu |",
         f"| Sự kiện trên trục thời gian | {p['events']} |", "",
         "Các bước trên trình duyệt:", ""]
    L += [f"- {s['step']}: {'đạt' if s['ok'] else 'không đạt ' + s.get('error', '')}" for s in u.get("steps", [])]
    L += ["", "![Phát lại](../img/ops-replay.png)", ""]
    q = r["report"]
    sm = q["summary"]
    L += ["## Báo cáo kết quả bay thử", "",
          f"B1 lập nháp {q['draft_after_landing_s']} s sau hạ cánh từ đúng gói đã phát lại ({'có' if q['same_record'] else 'không'}), "
          f"{q['groups']} nhóm, {q['limitations']} tuyên bố giới hạn phép đo; hạn ký {q['due_at']}. Trưởng bộ phận viết và ký trên màn hình "
          f"{q['signed_after_landing_s']} s sau hạ cánh; PDF tải về đúng mã băm đã ký: {'có' if q['pdf_sha256_ok'] else 'không'}.", "",
          f"Số liệu B1 tính: bay {sm['airborne_s']} s, {sm['distance_km']} km, {sm['share_in_normal_pct']}% thời gian trong vùng bình thường, "
          f"đường truyền suy giảm {sm['c2_degraded_s']} s, mất {sm['c2_lost_events']} lần, {sm['gaps_over_2s']} khoảng mất dữ liệu > 2 s, "
          f"{sm['commands']} lệnh tới phương tiện, {sm['alerts']} cảnh báo.", "", "Các bước trên trình duyệt:", ""]
    L += [f"- {s['step']}: {'đạt' if s['ok'] else 'không đạt ' + s.get('error', '')}" for s in q["ui"].get("steps", [])]
    L += ["", "![Báo cáo nháp](../img/ops-report.png)", ""]
    e = r["export"]
    g, a = e["regulator"], e["auditor"]
    L += ["## Trích xuất gói (AT-11)", "",
          "| Người trích xuất | Mục đích | Bản | Trường cá nhân làm mờ | Người thao tác trong audit.json | Mã băm, gói gốc, từng tệp |",
          "|---|---|---|---|---|---|",
          f"| Cơ quan quản lý | {g['purpose']} | {g['profile']} | {g['redacted_fields']} | {', '.join(g['people'])} | "
          f"{'đúng' if g['sha256_ok'] and g['derived_from_ok'] and g['files_ok'] else 'sai'} |",
          f"| Kiểm toán | {a['purpose']} | {a['profile']} | {a['redacted_fields']} | {', '.join(a['people'])} | "
          f"{'đúng' if a['sha256_ok'] and a['derived_from_ok'] and a['files_ok'] else 'sai'} |", "",
          f"Định dạng trong bản trích xuất: CSV ({g['formats']['csv']} dòng), Parquet, GeoJSON, KML, JSON, PDF: "
          f"{'đủ' if all(g['formats'].values()) else 'thiếu'}. Cơ quan quản lý đòi bản đầy đủ: {e['full_denied_status']}; thiếu mục đích: "
          f"{e['no_purpose_status']}; tải gói gốc: {e['raw_download_regulator_status']}. Thời hạn lưu chạy thử: nhóm chưa chốt hạn "
          f"{', '.join(e['retention_dry_run']['skipped']) or 'không'}, không xoá gì.", ""]
    q = r["readonly"]
    lv = q["live"]
    L += ["## Tài khoản chỉ đọc (AT-12)", "",
          f"Khi chuyến đang bay, cơ quan quản lý đọc I-03 `/oversight/v1/snapshot` trong {lv['snapshot_ms']} ms: trạng thái {lv['state']}, "
          f"tuổi dữ liệu {lv['age_s']} s, độ cao {lv['altitude']}, vận tốc {lv['velocity']}, {lv['projection']} điểm dự đoán, khối "
          f"{', '.join(lv['volumes'])}; khối đang kích hoạt {', '.join(lv['blocks_active'])}; GeoJSON có {', '.join(lv['geojson_kinds'])}; "
          f"danh sách chuyến đã xếp lịch có chuyến này: {'có' if lv['scheduled_listed'] else 'không'}.", "",
          "| Tài khoản | Thao tác ghi đã thử (từ hợp đồng OpenAPI) | Mã trả về | Không bị từ chối |", "|---|---|---|---|"]
    L += [f"| {w} | {x['operations']} | {', '.join(f'{k}: {v}' for k, v in sorted(x['codes'].items()))} | "
          f"{'; '.join(x['not_denied']) or 'không có'} |" for w, x in q["sweep"].items()]
    L += ["", "Đọc bằng tài khoản cơ quan quản lý: " + ", ".join(f"`{k}` {v}" for k, v in q["reads"].items()) + ".", "",
          "Màn hình, tài khoản cơ quan quản lý:", ""]
    L += [f"- {s['step']}: {'đạt' if s['ok'] else 'không đạt ' + s.get('error', '')}" for s in q["ui"].get("steps", [])]
    L += ["", "![Bản đồ trực tiếp, tài khoản cơ quan quản lý](../img/ops-live-regulator.png)", ""]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8011")
    ap.add_argument("--mqtt", default="localhost:1883")
    ap.add_argument("--mavlink", default="127.0.0.1:14560")
    ap.add_argument("--img", default="docs/img")
    ap.add_argument("--out", default="docs/acceptance/step6")
    a = ap.parse_args()
    t0 = dt.datetime.now(dt.timezone.utc)
    run = Step6(a)
    run.setup()
    rp = run.replay()
    res = {"replay": rp, "report": run.report(rp["flight_id"], rp["record_id"])}
    res["export"] = run.export(run.b1.ok("GET", f"/v1/records/{rp['record_id']}", run.aud).json())
    res["readonly"] = run.readonly(rp["record_id"], res["report"]["report_id"])
    run.fleet.close()
    out = {"run": {"started_at": t0.isoformat(), "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(), "base": a.base}, **res}
    p = ROOT / a.out
    p.with_suffix(".json").write_text(json.dumps(out, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    p.with_suffix(".md").write_text(markdown(out), encoding="utf-8")
    print(json.dumps({k: v["pass"] for k, v in res.items()}, ensure_ascii=False))
    return 0 if all(v["pass"] for v in res.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
