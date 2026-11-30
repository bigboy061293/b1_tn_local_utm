"""Thử màn hình thang dừng trên /ops/live với bản sao số đang bay (bước 5).

Dùng phần chuẩn bị của tools/at_step5_twin.py: hai phương tiện (HTTPS ở khối 1, MQTT ở khối 2) bay dọc tuyến, rồi
tools/at_step5_ui.js bấm trên trang như cán bộ trực và Trưởng bộ phận. Ảnh lưu ở docs/img/.

    python tools/at_step5_ui.py --base http://localhost:8011
"""
from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.at_step4_twin import token  # noqa: E402
from tools.at_step5_twin import Run, along  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8011")
    ap.add_argument("--mqtt", default="localhost:1883")
    ap.add_argument("--mavlink", default="127.0.0.1:14560")
    ap.add_argument("--img", default="docs/img")
    a = ap.parse_args()
    run = Run(a)
    run.setup()
    fa = run.fly("A", "https", ["block-1"], along(2, 14), speed=8.0)
    fb = run.fly("B", "mqtt", ["block-2"], along(16, 29), speed=8.0)
    run.airborne([fa, fb])
    time.sleep(2)
    ref = run.b1.ok("GET", f"/v1/flights/{fa}", run.aud).json()["request_ref"]
    dev = ROOT / ".dev"
    (dev / "at5-ui-dso.tok").write_text(token(run.dso))
    (dev / "at5-ui-head.tok").write_text(token(run.head))
    out = subprocess.run(["node", "tools/at_step5_ui.js", a.base, str(dev / "at5-ui-dso.tok"), str(dev / "at5-ui-head.tok"),
                          str(ROOT / a.img), ref], cwd=ROOT, capture_output=True, text=True, timeout=300)
    run.fleet.close()
    res = json.loads(out.stdout.strip().splitlines()[-1]) if out.stdout.strip() else {"error": out.stderr[-1000:]}
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res.get("steps") and all(s["ok"] for s in res["steps"]) and not res.get("page_errors") else 1


if __name__ == "__main__":
    sys.exit(main())
