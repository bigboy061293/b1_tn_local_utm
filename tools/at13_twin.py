"""AT-13 (Thay nhà cung cấp): thay một thành phần lưu trữ và một mô-đun kết nối mà không sửa lớp quy tắc.

Tiêu chí (Đặc tả Mục 9): thay một thành phần lưu trữ hoặc một mô-đun kết nối không sửa lớp quy tắc. Script chứng minh bằng
hai phần đo được:

1. **Lớp quy tắc không đổi:** so mã hiện tại với nhánh gốc (`--base`, mặc định `origin/main` trước khi thêm kho mới):
   không tệp nào của lớp quy tắc thay đổi; chỉ mô-đun kho, cấu hình và chỗ lắp ghép (`b1/app.py`) đổi.
2. **Cùng bộ kiểm thử, đổi thành phần bằng cấu hình:**
   - kho gói hồ sơ `B1_RECORDS_STORE=file` (thư mục) và `pg` (bảng PostgreSQL chỉ ghi thêm): bộ kiểm thử gói hồ sơ, báo
     cáo, quản lý dữ liệu (AT-11) chạy qua với cả hai;
   - mô-đun I-02 `B1_I02_CONNECTOR=mock` và `manual`: bộ kiểm thử đăng ký, xếp lịch, AT-01 chạy qua với cả hai (trừ bài
     riêng của dữ liệu giả lập I-02).

Chạy (cần PostgreSQL cục bộ như bộ kiểm thử):
    python tools/at13_twin.py --base <commit trước khi thêm kho mới> --out docs/acceptance/step8-at13
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

# Lớp quy tắc: dịch vụ nghiệp vụ, không gồm mô-đun kho, mô-đun kết nối, cấu hình và chỗ lắp ghép.
RULE_LAYER = ["b1/registry", "b1/scheduling", "b1/airspace", "b1/operations", "b1/monitoring", "b1/control", "b1/incidents",
              "b1/surveillance", "b1/telemetry", "b1/degradation", "b1/datagov", "b1/netrid", "b1/records/service.py",
              "b1/records/reports.py", "b1/records/report.py", "b1/records/replay.py", "b1/records/pack.py",
              "b1/records/models.py", "b1/records/api.py", "b1/auth.py", "b1/identity", "b1/audit"]
ADAPTERS = {"b1/records/storage.py": "mô-đun kho gói hồ sơ", "b1/connectors/i02.py": "mô-đun kết nối I-02",
            "b1/config.py": "cấu hình", "b1/app.py": "chỗ lắp ghép"}

RUNS = [
    {"part": "storage", "component": "B1_RECORDS_STORE", "value": "file",
     "tests": ["tests/test_records.py", "tests/test_reports.py", "tests/test_datagov.py"], "k": None},
    {"part": "storage", "component": "B1_RECORDS_STORE", "value": "pg",
     "tests": ["tests/test_records.py", "tests/test_reports.py", "tests/test_datagov.py"], "k": None},
    {"part": "connector", "component": "B1_I02_CONNECTOR", "value": "mock",
     "tests": ["tests/test_registry.py", "tests/test_scheduling.py", "tests/test_at01_block_incomplete.py"], "k": "not i02_mock"},
    {"part": "connector", "component": "B1_I02_CONNECTOR", "value": "manual",
     "tests": ["tests/test_registry.py", "tests/test_scheduling.py", "tests/test_at01_block_incomplete.py"], "k": "not i02_mock"},
]


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def run_tests(run: dict) -> dict:
    env = {**os.environ, run["component"]: run["value"], "B1_TEST_REQUIRE_DB": "1"}
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *run["tests"]]
    if run["k"]:
        cmd += ["-k", run["k"]]
    t0 = dt.datetime.now(dt.timezone.utc)
    p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True)
    tail = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else p.stderr[-300:]
    counts = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|error|errors|skipped|deselected)", tail)}
    # Chắc chắn thành phần đã đổi thật: B1 dựng từ cùng biến môi trường dùng đúng kho, đúng mô-đun.
    probe = subprocess.run([sys.executable, "-c", PROBE], cwd=ROOT, env=env, capture_output=True, text=True)
    return {**run, "exit": p.returncode, "summary": tail, "counts": counts, "seconds": round((dt.datetime.now(dt.timezone.utc) - t0)
            .total_seconds(), 1), "in_use": probe.stdout.strip() or probe.stderr.strip()[-300:],
            "ok": p.returncode == 0 and counts.get("passed", 0) > 0 and not counts.get("failed") and not counts.get("skipped")}


PROBE = """
import sys
sys.path.insert(0, '.')
from b1.config import Settings
from b1.records import storage
from b1.connectors import i02
s = Settings()
store = {'file': storage.FileStore, 'pg': storage.PgStore}[s.records_store]
print(f"kho {store.name}, I-02 {i02.make(s.i02_connector, s.i02_mock_file).name}")
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--head", default=None, help="so nhánh gốc với commit này thay vì cây làm việc (chạy lại trên mã mới hơn: "
                                                   "--base 6606639~1 --head 6606639, commit thêm kho thứ hai)")
    ap.add_argument("--out", default="docs/acceptance/step8-at13")
    a = ap.parse_args()
    started = dt.datetime.now(dt.timezone.utc)
    base = git("rev-parse", "--short", a.base).strip()
    changed = [x for x in git("diff", "--name-only", a.base, *([a.head] if a.head else []), "--", "b1").split() if x]
    rule_changed = [x for x in changed if any(x == r or x.startswith(r.rstrip("/") + "/") for r in RULE_LAYER)]
    other = [x for x in changed if x not in rule_changed]
    guard = {"base": base, "head": git("rev-parse", "--short", a.head).strip() if a.head else "cây làm việc", "changed_b1": changed, "rule_layer_changed": rule_changed,
             "adapters_changed": {x: ADAPTERS.get(x, "khác") for x in other},
             "ok": not rule_changed and all(x in ADAPTERS for x in other)}
    runs = [run_tests(r) for r in RUNS]
    parts = {}
    for part in ("storage", "connector"):
        rs = [r for r in runs if r["part"] == part]
        same = len({r["counts"].get("passed") for r in rs}) == 1
        parts[part] = {"ok": all(r["ok"] for r in rs) and same, "same_count": same}
    result = {"run": {"started": started.isoformat(timespec="seconds"),
                      "finished": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")},
              "guard": guard, "runs": runs, "parts": parts,
              "ok": guard["ok"] and parts["storage"]["ok"] and parts["connector"]["ok"]}
    out = ROOT / a.out
    out.with_suffix(".json").write_text(json.dumps(result, ensure_ascii=False, indent=1))
    out.with_suffix(".md").write_text(render(result))
    print(json.dumps({"guard": guard["ok"], **{k: v["ok"] for k, v in parts.items()}}, ensure_ascii=False))
    return 0 if result["ok"] else 1


def render(r: dict) -> str:
    g, ps = r["guard"], r["parts"]
    yes = lambda b: "**ĐẠT**" if b else "**KHÔNG ĐẠT**"  # noqa: E731
    lines = [
        "# AT-13 Thay nhà cung cấp: chạy trên bản sao số",
        "",
        f"Chạy {r['run']['started']} → {r['run']['finished']} (UTC) bằng `tools/at13_twin.py`. Số liệu đầy đủ ở tệp .json cùng tên.",
        "",
        "## Kết quả",
        "",
        "| Phép thử | Số đo | Kết quả |",
        "|---|---|---|",
        f"| Lớp quy tắc không đổi | So `{g['base']}` với `{g.get('head', 'cây làm việc')}`: {len(g['rule_layer_changed'])} tệp lớp quy tắc đổi; tệp khác đổi: "
        f"{', '.join(f'`{k}` ({v})' for k, v in g['adapters_changed'].items()) or 'không'} | {yes(g['ok'])} |",
    ]
    for part, label in (("storage", "Thay thành phần lưu trữ"), ("connector", "Thay mô-đun kết nối")):
        rs = [x for x in r["runs"] if x["part"] == part]
        lines.append(f"| {label} | " + "; ".join(f"`{x['component']}={x['value']}` ({x['in_use']}): {x['summary']}" for x in rs)
                     + f" | {yes(ps[part]['ok'])} |")
    lines += [
        "",
        "## Thành phần đã thay",
        "",
        "**Kho gói hồ sơ.** Kho mới `pg` (`b1/records/storage.py`, `PgStore`) giữ gói hồ sơ và báo cáo PDF đã ký trong bảng "
        "`records.object_blob`, chỉ ghi thêm (trigger chặn UPDATE, DELETE, TRUNCATE). Kho cũ `file` là thư mục cục bộ ghi một "
        "lần. Hai kho cùng hợp đồng `put/get/exists` (ghi một lần, không ghi đè), có kiểm thử chung "
        "`test_record_store_contract`. Dịch vụ hồ sơ, báo cáo, phát lại, quản lý dữ liệu không đổi dòng nào; chỉ thêm một tham "
        "số kết nối CSDL ở chỗ lắp ghép `b1/app.py`.",
        "",
        "**Mô-đun I-02.** `mock` (dữ liệu giả lập) và `manual` (cán bộ đối chiếu tay khi chưa có API của Bộ Công an) chọn bằng "
        "`B1_I02_CONNECTOR`. Bỏ 4 bài `test_i02_mock_registration`, `test_i02_mock_rejections[…]` (kiểm chính dữ liệu giả lập) ở cả hai lượt.",
        "",
        "| Lượt | Thành phần đang dùng | Bộ kiểm thử | Kết quả | Thời gian (s) |",
        "|---|---|---|---|---|",
        *[f"| `{x['component']}={x['value']}` | {x['in_use']} | {', '.join(t.split('/')[-1] for t in x['tests'])} | {x['summary']} | "
          f"{x['seconds']} |" for x in r["runs"]],
        "",
        "## Giới hạn",
        "",
        "- Đổi kho khi đã có dữ liệu cần chép các đối tượng cũ sang kho mới trước (mã băm SHA-256 trong `records.flight_record` "
        "dùng để kiểm sau khi chép). Chưa có lệnh chép tự động.",
        "- Kho đối tượng có khoá WORM (S3 Object Lock) là kho thứ ba dự kiến khi chốt hạ tầng (D2); chưa làm vì cần thư viện "
        "boto3 và một máy chủ S3 để thử.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
