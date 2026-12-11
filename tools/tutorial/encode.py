"""Đổi video .webm do tools/tutorial/record.js quay sang .mp4 (H.264), tua nhanh các đoạn chờ dài và dời phụ đề .srt cho khớp.

Câu phụ đề nào hiện quá LONG giây (thường là lúc chờ phương tiện bay tới ranh, hạ cánh, B1 lập gói hồ sơ) thì giữ HEAD giây đầu
và TAIL giây cuối ở tốc độ thường, phần giữa tua nhanh cho còn khoảng FAST giây, có dòng chữ "Tua nhanh ×N" ở góc trên.

    python tools/tutorial/encode.py <thư mục video> <thư mục ra>
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

LONG, HEAD, TAIL, FAST = 20.0, 7.0, 4.0, 6.0
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def ts(s: float) -> str:
    ms = round(s * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def duration(p: pathlib.Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def plan(caps: list[dict], total: float) -> list[tuple[float, float, float]]:
    """Danh sách đoạn (bắt đầu, kết thúc, hệ số tốc độ) phủ toàn video."""
    fast = [(c["a"] + HEAD, c["b"] - TAIL) for c in caps if c["b"] - c["a"] > LONG]
    segs, t = [], 0.0
    for a, b in fast:
        segs.append((t, a, 1.0))
        segs.append((a, b, max(2.0, round((b - a) / FAST))))
        t = b
    segs.append((t, total, 1.0))
    return [s for s in segs if s[1] - s[0] > 0.05]


def remap(t: float, segs) -> float:
    out = 0.0
    for a, b, f in segs:
        if t >= b:
            out += (b - a) / f
        else:
            return out + max(0.0, t - a) / f
    return out


def encode(src: pathlib.Path, dst: pathlib.Path) -> None:
    name = src.stem
    caps = json.loads(src.with_suffix(".json").read_text())["captions"]
    segs = plan(caps, duration(src))
    srt = dst / f"{name}.srt"
    srt.write_text("\n".join(f"{i + 1}\n{ts(remap(c['a'], segs))} --> {ts(remap(c['b'], segs))}\n{c['text']}\n"
                             for i, c in enumerate(caps)), encoding="utf-8")
    # Mỗi đoạn mã hoá riêng rồi nối bằng concat demuxer (một đồ thị lọc nhiều trim trên cùng đầu vào tốn rất nhiều bộ nhớ).
    work = dst / f".{name}"
    work.mkdir(exist_ok=True)
    lst = []
    for i, (a, b, f) in enumerate(segs):
        vf = f"setpts=(PTS-STARTPTS)/{f}"
        if f > 1:
            vf += (f",drawtext=fontfile={FONT}:text='Tua nhanh ×{int(f)}':x=w-tw-30:y=24:fontsize=30:fontcolor=white"
                   f":box=1:boxcolor=0x0a1628@0.85:boxborderw=12")
        seg = work / f"{i:02d}.mp4"
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(src), "-an", "-vf", vf,
                        "-c:v", "libx264", "-preset", "slow", "-crf", "26", "-pix_fmt", "yuv420p", "-r", "25", "-threads", "2",
                        str(seg)], check=True)
        lst.append(f"file '{seg.name}'")
    (work / "list.txt").write_text("\n".join(lst) + "\n")
    mp4 = dst / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(work / "list.txt"), "-i", str(srt),
                    "-map", "0:v", "-map", "1:s", "-c:v", "copy", "-c:s", "mov_text", "-metadata:s:s:0", "language=vie",
                    "-movflags", "+faststart", str(mp4)], check=True)
    for x in work.iterdir():
        x.unlink()
    work.rmdir()
    print(f"{mp4.name}: {duration(mp4):.0f} s, {mp4.stat().st_size / 1e6:.1f} MB, tua nhanh {sum(1 for s in segs if s[2] > 1)} đoạn")


def main() -> int:
    src, dst = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    dst.mkdir(parents=True, exist_ok=True)
    for v in sorted(src.glob("*.webm")):
        encode(v, dst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
