"""Thử thực địa một trạm RIS (bước 7, Mục 8.1, 8.4). Chạy trên máy của người thử, trong mạng vận hành, đọc B1 bằng tài khoản
Trưởng bộ phận hoặc kỹ sư công nghệ thông tin. Mỗi phép thử ghi một tệp JSON vào thư mục kết quả; `report` gộp thành biên bản.

    export B1=https://b1.hanhlang.local B1_TOKEN_FILE=~/ops.token
    python tools/field_test.py --station RIS-1 --out ketqua/ baseline --minutes 30          # FT-2
    python tools/field_test.py --station RIS-1 --out ketqua/ l1                             # FT-3: rút cáp quang
    python tools/field_test.py --station RIS-1 --out ketqua/ l4 --minutes 120               # FT-4: ngắt điện lưới
    python tools/field_test.py --station RIS-1 --out ketqua/ l3 --edge http://<trạm>:8088   # FT-5: mất trung tâm
    python tools/field_test.py --station RIS-1 --out ketqua/ flight --uas-id <UAS ID> --since <giờ cất cánh>  # FT-6
    python tools/field_test.py --station RIS-1 --out ketqua/ report

FT-1 (kiểm thiết bị trước khi chạy) chạy trên máy trạm: `python -m edge check --config …`, lưu đầu ra `--json` vào
`ketqua/ft1.json`. Bước cần người làm (rút cáp, ngắt điện) hỏi rồi chờ Enter; `--action`, `--restore` thay bằng lệnh
(dùng khi diễn tập trên bản sao số). Quy trình đầy đủ: `docs/field-test-ris.md`.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import ssl
import subprocess
import sys
import time

import httpx

UTC = dt.timezone.utc
SURV_P95_MAX_S = 3.0      # Mục 8.1: độ trễ dữ liệu giám sát ≤3 s
STATUS_GAP_MAX_S = 5.0    # trạm im quá 5 s là mất trạm (L2)
POLICY_GRACE_S = 30.0     # trạm phải áp chính sách trong 30 s
UPS_MIN_H = 2.0           # Mục 8.4: lưu điện nuôi đường dữ liệu an toàn ≥2 giờ


def now() -> dt.datetime:
    return dt.datetime.now(UTC)


def iso(t: dt.datetime) -> str:
    return t.isoformat(timespec="seconds")


class B1:
    def __init__(self, base: str, token: str, verify):
        self.c = httpx.Client(base_url=base.rstrip("/"), headers={"Authorization": f"Bearer {token}"}, timeout=10, verify=verify)

    def quality(self, sid: str, since: dt.datetime, until: dt.datetime | None = None) -> dict:
        p = {"since": since.isoformat()}
        if until:
            p["until"] = until.isoformat()
        r = self.c.get(f"/v1/surveillance/stations/{sid}/quality", params=p)
        r.raise_for_status()
        return r.json()

    def degradation(self, sid: str) -> dict:
        r = self.c.get("/v1/surveillance/degradation")
        r.raise_for_status()
        d = r.json()
        return next(x for x in d["stations"] if x["station_id"] == sid) | {"locked_blocks": d["locked_blocks"]}


def step(msg: str, cmd: str | None) -> dt.datetime:
    """Bước người làm: chạy lệnh thay thế nếu có, không thì chờ Enter. Trả giờ bắt đầu bước."""
    print(f"\n>>> {msg}")
    if cmd:
        subprocess.run(cmd, shell=True, check=True)  # nosec B602 (lệnh do người thử đặt, chỉ khi diễn tập)
    else:
        input("    Nhấn Enter ngay khi làm xong… ")
    return now()


def wait_until(fn, timeout_s: float, every_s: float = 0.5):
    """Gọi fn tới khi trả giá trị khác None hoặc hết giờ. Trả (giá trị, giây đã chờ)."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout_s:
        v = fn()
        if v is not None:
            return v, round(time.monotonic() - t0, 2)
        time.sleep(every_s)
    return None, None


def when(fetch, pred):
    """Hàm cho wait_until: lấy trạng thái, trả nó nếu thoả điều kiện."""
    def f():
        x = fetch()
        return x if pred(x) else None
    return f


def crit(name: str, ok: bool | None, measured, limit, info: bool = False) -> dict:
    """Một tiêu chí. `info`: chỉ ghi nhận số đo để đánh giá, không làm phép thử không đạt."""
    return {"criterion": name, "pass": None if info else ok, "measured": measured, "limit": limit, **({"info": True} if info else {})}


def safety_streams(q: dict) -> dict:
    """p95 nguồn → B1 (cộng p95 hai chặng, thiên về an toàn) cho từng luồng an toàn có bản ghi gửi ngay."""
    out = {}
    for s in ("adsb", "rid", "status", "weather"):
        x = q["streams"].get(s)
        if not x or not x["station_to_b1_s"]:
            continue
        src = (x["source_to_station_s"] or {}).get("p95", 0.0) if s in ("adsb", "rid") else 0.0
        out[s] = round(x["station_to_b1_s"]["p95"] + max(0.0, src), 3)
    return out


# ---------------- các phép thử ----------------

def ft_baseline(b1: B1, a) -> dict:
    """FT-2: chạy bình thường (cáp quang, điện lưới) trong `minutes` phút, đo độ trễ và tính liên tục."""
    t0 = now()
    print(f"Đo {a.minutes} phút từ {iso(t0)} (Ctrl+C để dừng sớm)…")
    try:
        time.sleep(a.minutes * 60)
    except KeyboardInterrupt:
        pass
    q = b1.quality(a.station, t0, now())
    p95 = safety_streams(q)
    st = q["streams"].get("status") or {}
    crits = [crit("Đồng hồ trạm đồng bộ", q["clock"]["ptp_locked"] is True, q["clock"], "ptpLocked"),
             crit("Có dữ liệu ADS-B", "adsb" in p95, q["streams"].get("adsb", {}).get("n_live", 0), "> 0 bản ghi"),
             crit("Độ trễ dữ liệu giám sát p95 (nguồn → B1)", bool(p95) and max(p95.values()) <= SURV_P95_MAX_S, p95, f"≤ {SURV_P95_MAX_S} s"),
             crit("Trạm không mất liên lạc", st.get("max_gap_s") is not None and st["max_gap_s"] <= STATUS_GAP_MAX_S,
                  st.get("max_gap_s"), f"khoảng trống trạng thái ≤ {STATUS_GAP_MAX_S} s")]
    return {"test": "FT-2", "name": "Độ trễ và tính liên tục khi bình thường", "from": iso(t0), "to": iso(now()),
            "criteria": crits, "quality": q}


def ft_l1(b1: B1, a) -> dict:
    """FT-3: mất cáp quang, trạm chạy 4G/5G (L1). Đo giờ B1 thấy L1, giờ trạm áp chính sách, dữ liệu an toàn vẫn chạy."""
    t_cut = step("Rút cáp quang của trạm (để trạm tự chuyển sang 4G/5G).", a.action)
    deg = lambda: b1.degradation(a.station)  # noqa: E731
    seen, t_seen = wait_until(when(deg, lambda d: d["level"] == "L1"), 60)
    applied, t_app = wait_until(when(deg, lambda d: d["level"] == "L1" and d["policy_applied"]), 60)
    t_app = None if t_app is None or t_seen is None else round(t_seen + t_app, 2)  # tính từ lúc rút cáp
    time.sleep(a.hold_s)
    d = b1.degradation(a.station)
    t_back = step("Cắm lại cáp quang.", a.restore)
    back, t_l0 = wait_until(when(deg, lambda d: d["level"] == "L0"), 60)
    q = b1.quality(a.station, t_cut, now())
    st = q["streams"].get("status") or {}
    crits = [crit("B1 thấy L1", t_seen is not None, t_seen, "có, tính bằng giây"),
             crit("Trạm áp chính sách L1", t_app is not None and t_app <= POLICY_GRACE_S, t_app, f"≤ {POLICY_GRACE_S} s"),
             crit("Video hạ xuống 1080p", d.get("video_mode") == "1080p", d.get("video_mode"), "1080p"),
             crit("Dữ liệu an toàn vẫn gửi", (d.get("safety_kbps") or 0) > 0 and (st.get("max_gap_s") or 99) <= STATUS_GAP_MAX_S,
                  {"safety_kbps": d.get("safety_kbps"), "status_max_gap_s": st.get("max_gap_s")}, f"> 0, khoảng trống ≤ {STATUS_GAP_MAX_S} s"),
             crit("Dữ liệu an toàn trong 0,15 Mbit/s", (d.get("safety_kbps") or 0) <= 150, d.get("safety_kbps"), "≤ 150 kbit/s"),
             crit("Trở lại L0 khi có cáp", t_l0 is not None, t_l0, "có")]
    return {"test": "FT-3", "name": "L1: mất cáp quang, chạy 4G/5G", "from": iso(t_cut), "to": iso(now()), "restore_at": iso(t_back),
            "criteria": crits, "degradation_during": d, "quality": q}


def ft_l4(b1: B1, a) -> dict:
    """FT-4: mất điện lưới (L4). Ghi phút lưu điện còn lại mỗi `every_s` giây trong `minutes` phút."""
    t_cut = step("Ngắt điện lưới vào trạm (aptomat nguồn vào bộ lưu điện).", a.action)
    seen, t_seen = wait_until(when(lambda: b1.degradation(a.station), lambda d: d["level"] == "L4"), 60)
    log, lost = [], 0
    end = time.monotonic() + a.minutes * 60
    try:
        while time.monotonic() < end:
            d = b1.degradation(a.station)
            log.append({"t": iso(now()), "level": d["level"], "ups_minutes_left": d["ups_minutes_left"], "camera_on": d["camera_on"],
                        "spectrum_on": d["spectrum_on"], "safety_kbps": d["safety_kbps"], "last_seen_s": d["last_seen_s"]})
            lost += d["level"] == "L2"
            time.sleep(a.every_s)
    except KeyboardInterrupt:
        pass
    elapsed_min = (now() - t_cut).total_seconds() / 60
    t_back = step("Cấp lại điện lưới.", a.restore)
    q = b1.quality(a.station, t_cut, t_back)
    st = q["streams"].get("status") or {}
    left = next((x["ups_minutes_left"] for x in reversed(log) if x["ups_minutes_left"] is not None), None)
    full = elapsed_min >= UPS_MIN_H * 60
    est = None if left is None else round(elapsed_min + left, 1)
    crits = [crit("B1 thấy L4", t_seen is not None, t_seen, "có"),
             crit("Tắt camera và giám sát phổ", bool(log) and all(not x["camera_on"] and not x["spectrum_on"] for x in log[1:]),
                  "xem nhật ký", "tắt suốt thời gian chạy lưu điện"),
             crit("Đường dữ liệu an toàn không mất", lost == 0 and (st.get("max_gap_s") or 99) <= STATUS_GAP_MAX_S,
                  {"lan_L2": lost, "status_max_gap_s": st.get("max_gap_s")}, "không lần nào mất trạm"),
             crit("Lưu điện ≥ 2 giờ" + ("" if full else " (ước tính từ phút còn lại)"),
                  (lost == 0) if full else (est is not None and est >= UPS_MIN_H * 60),
                  {"da_chay_phut": round(elapsed_min, 1), "con_lai_phut": left, "uoc_tinh_tong_phut": est}, f"≥ {UPS_MIN_H * 60:.0f} phút")]
    return {"test": "FT-4", "name": "L4: mất điện lưới, chạy lưu điện", "from": iso(t_cut), "to": iso(t_back), "criteria": crits,
            "ups_log": log, "quality": q}


def ft_l3(b1: B1, a) -> dict:
    """FT-5: trạm mất liên lạc với trung tâm (L3 với trạm này). Trạm vẫn ghi, màn hình tối thiểu chạy, gửi bù đủ khi có lại."""
    edge = httpx.Client(base_url=a.edge.rstrip("/"), timeout=5) if a.edge else None
    t_cut = step("Chặn đường từ trạm tới trung tâm (tắt cổng vào 9443 hoặc chặn ở tường lửa), giữ điện và cảm biến của trạm.", a.action)
    time.sleep(a.minutes * 60)
    st_edge = edge.get("/api/state").json() if edge else None
    t_back = step("Mở lại đường tới trung tâm.", a.restore)
    drained, t_drain = (wait_until(when(lambda: edge.get("/api/state").json(),
                                        lambda s: s["buffered_records"] == 0 and s["central_reachable"]), 600, 1.0)
                        if edge else (None, None))
    time.sleep(3)
    q = b1.quality(a.station, t_cut - dt.timedelta(seconds=30), now())
    st = q["streams"].get("status") or {}
    nb = sum(x["n_backfill"] for x in q["streams"].values())
    crits = [crit("Màn hình tối thiểu thấy mất trung tâm, vẫn có dữ liệu", None if not st_edge else
                  (st_edge["central_reachable"] is False and st_edge["records_last_60s"] > 0),
                  None if not st_edge else {k: st_edge[k] for k in ("central_reachable", "buffered_records", "records_last_60s")},
                  "mất trung tâm, có bản ghi 60 s gần nhất"),
             crit("Gửi bù xong", None if not edge else t_drain is not None, t_drain, "hết bản ghi chờ"),
             crit("B1 nhận bản ghi gửi bù", nb > 0, nb, "> 0"),
             crit("Không thủng dữ liệu (theo giờ trạm)", (st.get("max_gap_s") or 99) <= STATUS_GAP_MAX_S, st.get("max_gap_s"),
                  f"khoảng trống trạng thái ≤ {STATUS_GAP_MAX_S} s")]
    return {"test": "FT-5", "name": "L3: trạm mất liên lạc trung tâm, gửi bù", "from": iso(t_cut), "to": iso(t_back),
            "criteria": crits, "edge_during": st_edge, "quality": q}


def ft_flight(b1: B1, a) -> dict:
    """FT-6: bay thử có Broadcast Remote ID qua vùng phủ của trạm. Tần suất ≥1 Hz, độ trễ ≤3 s."""
    since = dt.datetime.fromisoformat(a.since) if a.since else now() - dt.timedelta(minutes=a.minutes)
    until = dt.datetime.fromisoformat(a.until) if a.until else now()
    q = b1.quality(a.station, since, until)
    r = next((x for x in q["rid"] if x["uas_id"] == a.uas_id), None)
    p95 = safety_streams(q).get("rid")
    crits = [crit("Trạm nhận Remote ID của phương tiện", r is not None, None if not r else r["n"], "> 0"),
             crit("Tần suất Remote ID ≥ 1 Hz", r is not None and (r["rate_hz"] or 0) >= 1.0, None if not r else r["rate_hz"], "≥ 1 Hz"),
             crit("Mất bản tin Remote ID (khoảng > 1,5 s)", None, None if not r else
                  {"max_gap_s": r["max_gap_s"], "missed_gaps": r["missed_gaps"]}, "ghi nhận để đánh giá vùng phủ", info=True),
             crit("Độ trễ Remote ID p95 (nguồn → B1)", p95 is not None and p95 <= SURV_P95_MAX_S, p95, f"≤ {SURV_P95_MAX_S} s")]
    return {"test": "FT-6", "name": "Bay thử: Remote ID qua trạm", "from": iso(since), "to": iso(until), "uas_id": a.uas_id,
            "criteria": crits, "quality": q}


# ---------------- biên bản ----------------

def fmt(v) -> str:
    if isinstance(v, dict):
        return ", ".join(f"{k}: {fmt(x)}" for k, x in v.items())
    if isinstance(v, float):
        return f"{v:g}"
    return "" if v is None else str(v)


def report(out: pathlib.Path, station: str) -> str:
    lines = [f"# Biên bản thử thực địa trạm {station}", "", f"Lập lúc {iso(now())} (UTC) từ thư mục kết quả `{out.name}`.", ""]
    ft1 = out / "ft1.json"
    if ft1.exists():
        lines += ["## FT-1 Kiểm thiết bị trước khi chạy", "", "| Mục | Kết quả | Chi tiết |", "|---|---|---|"]
        lines += [f"| {c['check']} | {'Đạt' if c['ok'] else '**Không đạt**'} | {c['detail']} |" for c in json.loads(ft1.read_text())]
        lines.append("")
    summary = []
    for f in sorted(out.glob("FT-*.json")):
        r = json.loads(f.read_text())
        ok = all(c["pass"] is not False for c in r["criteria"])
        summary.append((r["test"], r["name"], ok))
        lines += [f"## {r['test']} {r['name']}", "", f"Từ {r['from']} tới {r['to']} (UTC).", "",
                  "| Tiêu chí | Đo được | Mức | Kết quả |", "|---|---|---|---|"]
        for c in r["criteria"]:
            res = "Ghi nhận" if c.get("info") else "Đạt" if c["pass"] else ("Không kiểm" if c["pass"] is None else "**Không đạt**")
            lines.append(f"| {c['criterion']} | {fmt(c['measured'])} | {c['limit']} | {res} |")
        lines.append("")
    head = ["## Tổng hợp", "", "| Phép thử | Kết quả |", "|---|---|"] + \
           [f"| {t} {n} | {'Đạt' if ok else '**Không đạt**'} |" for t, n, ok in summary] + \
           ["", "Người thử: ……………… Kỹ sư công nghệ thông tin: ……………… Trưởng bộ phận xác nhận: ………………", ""]
    return "\n".join(lines[:4] + head + lines[4:])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--b1", default=os.environ.get("B1"))
    ap.add_argument("--token-file", default=os.environ.get("B1_TOKEN_FILE"))
    ap.add_argument("--ca", help="CA của cổng vào B1")
    ap.add_argument("--station", required=True)
    ap.add_argument("--out", required=True, type=pathlib.Path)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("baseline", "l1", "l4", "l3", "flight"):
        p = sub.add_parser(name)
        p.add_argument("--action", help="lệnh thay cho bước người làm (diễn tập)")
        p.add_argument("--restore", help="lệnh khôi phục (diễn tập)")
        p.add_argument("--minutes", type=float, default={"baseline": 30, "l4": 120, "l3": 5, "flight": 30}.get(name, 1))
        p.add_argument("--hold-s", type=float, default=60, help="giữ trạng thái suy giảm bao lâu trước khi khôi phục (L1)")
        p.add_argument("--every-s", type=float, default=10)
        p.add_argument("--edge", help="URL màn hình tối thiểu của trạm (L3)")
        p.add_argument("--uas-id")
        p.add_argument("--since"), p.add_argument("--until")
    sub.add_parser("report")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.cmd == "report":
        md = report(a.out, a.station)
        (a.out / "bien-ban.md").write_text(md, encoding="utf-8")
        print(md)
        return 0
    if not a.b1 or not a.token_file:
        ap.error("cần --b1 và --token-file (hoặc biến B1, B1_TOKEN_FILE)")
    b1 = B1(a.b1, pathlib.Path(a.token_file).expanduser().read_text().strip(), ssl.create_default_context(cafile=a.ca) if a.ca else True)
    fn = {"baseline": ft_baseline, "l1": ft_l1, "l4": ft_l4, "l3": ft_l3, "flight": ft_flight}[a.cmd]
    if a.cmd == "flight" and not a.uas_id:
        ap.error("flight cần --uas-id")
    res = fn(b1, a)
    (a.out / f"{res['test']}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for c in res["criteria"]:
        print(f"{'GHI ' if c.get('info') else 'ĐẠT ' if c['pass'] else ('—   ' if c['pass'] is None else 'LỖI ')} {c['criterion']}: {fmt(c['measured'])} (mức {c['limit']})")
    return 0 if all(c["pass"] is not False for c in res["criteria"]) else 1


if __name__ == "__main__":
    sys.exit(main())
