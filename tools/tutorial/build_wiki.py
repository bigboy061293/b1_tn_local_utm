"""Tách docs/huong-dan-su-dung/README.md thành các trang wiki trong docs/wiki/.

README.md là bản gốc duy nhất (dùng cả cho bản PDF). Sau khi sửa README, chạy lại:

    python tools/tutorial/build_wiki.py            # ghi docs/wiki/
    python tools/tutorial/build_wiki.py --check    # chỉ kiểm, báo lỗi nếu docs/wiki/ chưa cập nhật

Mỗi mục cấp 2 ("## 3. ...", "## Phụ lục A. ...") thành một trang; "Mục 4.3", "Phụ lục A" được đổi
thành liên kết tới đúng trang và đề mục. Các trang dùng được trên GitHub (xem thẳng trong repo) và
chép nguyên sang GitHub Wiki cũng được (có _Sidebar.md, Home.md).
"""
from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "docs" / "huong-dan-su-dung" / "README.md"
OUT = ROOT / "docs" / "wiki"
IMG = "../huong-dan-su-dung/img/"
VIDEO = "../huong-dan-su-dung/video/"

VIDEOS = {
    "1": "01-dang-ky-va-dat-lich",
    "2": "02-vung-troi-va-cho-phep-cat-canh",
    "3": "03-theo-doi-chuyen-bay",
    "4": "04-xu-ly-xung-dot-va-bat-thuong",
    "5": "05-suy-giam-he-thong",
    "6": "06-ket-thuc-chuyen-va-bao-cao",
}

# số mục cấp 2 -> tên tệp trang
PAGES = {
    "1": "Home",
    "2": "02-Vai-tro-va-quyen",
    "3": "03-Ho-so-va-dat-lich",
    "4": "04-Vung-troi-va-cho-phep-cat-canh",
    "5": "05-Theo-doi-chuyen-bay",
    "6": "06-Xu-ly-xung-dot-va-bat-thuong",
    "7": "07-Suy-giam-he-thong",
    "8": "08-Sau-chuyen-bay",
    "9": "09-Cau-hoi-thuong-gap",
    "A": "Phu-luc-A-Lenh-mau-API",
    "B": "Phu-luc-B-Thuat-ngu",
    "C": "Phu-luc-C-Gioi-han",
    "D": "Phu-luc-D-Quay-lai-video",
}

H2 = re.compile(r"^## (?:(\d+)\.|Phụ lục ([A-Z])\.)\s*(.*)$")
H3 = re.compile(r"^### (\d+\.\d+)\s")
FENCE = re.compile(r"^\s*```")
REF = re.compile(r"(Mục|mục) (\d+)(?:\.(\d+))?(?:–(\d+)\.(\d+))?|Phụ lục ([A-D])(?![\w])")


def slug(heading: str) -> str:
    """Neo đề mục kiểu GitHub."""
    text = re.sub(r"`([^`]*)`", r"\1", heading).strip().lower()
    text = "".join(ch for ch in text if ch in " -_" or unicodedata.category(ch)[0] in "LN" or unicodedata.category(ch) == "Mn")
    return text.replace(" ", "-")


def split(src: str):
    """Trả về (phần đầu, [(khoá, tiêu đề, các dòng)])."""
    head: list[str] = []
    sections: list[tuple[str, str, list[str]]] = []
    in_code = False
    for line in src.splitlines():
        if FENCE.match(line):
            in_code = not in_code
        m = None if in_code else H2.match(line)
        if m:
            sections.append((m.group(1) or m.group(2), line[3:].strip(), [line]))
        elif sections:
            sections[-1][2].append(line)
        else:
            head.append(line)
    return head, sections


def anchors(sections) -> dict[str, tuple[str, str]]:
    """'4.3' -> (trang, neo); '4' / 'A' -> (trang, '')."""
    out: dict[str, tuple[str, str]] = {}
    for key, _title, lines in sections:
        page = PAGES[key]
        out[key] = (page, "")
        in_code = False
        for line in lines:
            if FENCE.match(line):
                in_code = not in_code
            m = None if in_code else H3.match(line)
            if m:
                out[m.group(1)] = (page, slug(line[4:]))
    return out


def link(target: tuple[str, str], here: str) -> str:
    page, anchor = target
    path = "" if page == here else f"{page}.md"
    return f"{path}#{anchor}" if anchor else (path or "#")


def rewrite(lines: list[str], here: str, amap) -> list[str]:
    out = []
    in_code = False
    for line in lines:
        if FENCE.match(line):
            in_code = not in_code
            out.append(line)
            continue
        if in_code or line.startswith("#"):
            out.append(line)
            continue
        line = line.replace("](img/", f"]({IMG}")

        def sub(m: re.Match) -> str:
            if m.group(6):
                return f"[{m.group(0)}]({link(amap[m.group(6)], here)})"
            key = f"{m.group(2)}.{m.group(3)}" if m.group(3) else m.group(2)
            if key not in amap:
                return m.group(0)
            return f"[{m.group(0)}]({link(amap[key], here)})"

        # không đụng vào chữ đã nằm trong liên kết hoặc mã
        parts = re.split(r"(`[^`]*`|\[[^\]]*\]\([^)]*\))", line)
        line = "".join(p if i % 2 else REF.sub(sub, p) for i, p in enumerate(parts))
        # cột video trong bảng danh sách video: tên tệp -> liên kết tải/xem
        for name in VIDEOS.values():
            line = line.replace(f"`{name}.mp4`", f"[`{name}.mp4`]({VIDEO}{name}.mp4) ([phụ đề]({VIDEO}{name}.srt))")
        out.append(line)
    return out


def video_line(title: str) -> list[str]:
    m = re.search(r"· Video (\d)", title)
    if not m:
        return []
    name = VIDEOS[m.group(1)]
    return ["", f"> ▶ **Video {m.group(1)}:** [{name}.mp4]({VIDEO}{name}.mp4) · phụ đề [{name}.srt]({VIDEO}{name}.srt)"]


def nav(order: list[tuple[str, str]], i: int) -> str:
    bits = []
    if i > 0:
        bits.append(f"← [{order[i - 1][1]}]({order[i - 1][0]}.md)")
    bits.append("[Mục lục](Home.md#mục-lục)")
    if i + 1 < len(order):
        bits.append(f"[{order[i + 1][1]}]({order[i + 1][0]}.md) →")
    return " · ".join(bits)


def short(title: str) -> str:
    return re.sub(r"\s*·\s*Video \d", "", title)


def build() -> dict[str, str]:
    head, sections = split(SRC.read_text(encoding="utf-8"))
    amap = anchors(sections)
    order = [(PAGES[k], short(t)) for k, t, _ in sections]
    pages: dict[str, str] = {}
    note = "<!-- Tự sinh từ docs/huong-dan-su-dung/README.md bằng tools/tutorial/build_wiki.py. Đừng sửa tay. -->"

    toc = ["## Mục lục", ""]
    for key, title, lines in sections:
        toc.append(f"- [{short(title)}]({PAGES[key]}.md)")
        in_code = False
        for line in lines:
            if FENCE.match(line):
                in_code = not in_code
            if not in_code and H3.match(line):
                num = H3.match(line).group(1)
                toc.append(f"  - [{line[4:].strip()}]({link(amap[num], '')})")
    toc.append("")

    for i, (key, title, lines) in enumerate(sections):
        page = PAGES[key]
        body = rewrite(lines, page, amap)
        body = [f"# {short(title)}"] + video_line(title) + body[1:]
        top = [note, ""]
        if page == "Home":
            intro = rewrite(head, page, amap)
            intro += [
                "",
                "> Bản đọc liền một tệp: [docs/huong-dan-su-dung/README.md](../huong-dan-su-dung/README.md). "
                "Video: thư mục [docs/huong-dan-su-dung/video/](../huong-dan-su-dung/video/).",
                "",
            ]
            text = "\n".join(top + intro + toc + body[0:1] + ["", nav(order, i), ""] + body[1:])
            text = text.replace("# Hướng dẫn sử dụng B1\n", "# Wiki hướng dẫn sử dụng B1\n", 1)
        else:
            text = "\n".join(top + [body[0], "", nav(order, i)] + body[1:])
        text = text.rstrip() + "\n\n---\n\n" + nav(order, i) + "\n"
        pages[f"{page}.md"] = text

    side = ["**[Hướng dẫn sử dụng B1](Home.md)**", ""]
    side += [f"- [{t}]({p}.md)" for p, t in order]
    pages["_Sidebar.md"] = "\n".join(side) + "\n"
    return pages


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    pages = build()
    stale = [n for n, t in pages.items() if not (OUT / n).exists() or (OUT / n).read_text(encoding="utf-8") != t]
    extra = sorted(p.name for p in OUT.glob("*.md") if p.name not in pages) if OUT.exists() else []
    if args.check:
        if stale or extra:
            print("docs/wiki/ chưa khớp README, chạy: python tools/tutorial/build_wiki.py", file=sys.stderr)
            print("  khác:", ", ".join(stale + extra), file=sys.stderr)
            return 1
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    for name in extra:
        (OUT / name).unlink()
    for name, text in pages.items():
        (OUT / name).write_text(text, encoding="utf-8")
    print(f"{len(pages)} trang -> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
