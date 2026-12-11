"""Cắt ảnh minh hoạ cho docs/huong-dan-su-dung/ từ video đã quay: mỗi ảnh lấy ở cuối câu phụ đề chứa đoạn chữ đã định.

    python tools/tutorial/frames.py <thư mục video> docs/huong-dan-su-dung/img
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

SHOTS = [
    ("01-dang-ky-va-dat-lich", "Trang đầu cho biết", "portal-tong-quan"),
    ("01-dang-ky-va-dat-lich", "Ghi mã thiết bị quản lý", "portal-phuong-tien"),
    ("01-dang-ky-va-dat-lich", "Năm giấy tờ đã nộp", "portal-giay-to"),
    ("01-dang-ky-va-dat-lich", "Trước khi gửi, Cổng xem trước", "portal-dat-lich"),
    ("01-dang-ky-va-dat-lich", "Chi tiết yêu cầu ghi rõ", "portal-lich-su-chan"),
    ("01-dang-ky-va-dat-lich", "Thao tác qua API · Trưởng bộ phận xác nhận", "api-xac-nhan-ho-so"),
    ("01-dang-ky-va-dat-lich", "Xung đột lịch", "api-xep-lich"),
    ("01-dang-ky-va-dat-lich", "Kết quả trên Cổng", "portal-xep-mot-phan"),
    ("02-vung-troi-va-cho-phep-cat-canh", "Xanh: đang kích hoạt", "ops-vung-troi"),
    ("02-vung-troi-va-cho-phep-cat-canh", "“Gói dữ liệu”", "ops-goi-du-lieu"),
    ("02-vung-troi-va-cho-phep-cat-canh", "Khối 1 chuyển xanh", "ops-kich-hoat"),
    ("02-vung-troi-va-cho-phep-cat-canh", "Cho phép cất cánh (F-04)", "api-cho-phep-409"),
    ("02-vung-troi-va-cho-phep-cat-canh", "cất cánh: B1 nhận telemetry", "live-cat-canh"),
    ("03-theo-doi-chuyen-bay", "Bảng “Chuyến đang bay”", "live-tong-quan"),
    ("03-theo-doi-chuyen-bay", "Cảnh báo NGUY CẤP", "live-tau-bay-co-nguoi-lai"),
    ("03-theo-doi-chuyen-bay", "Ra khỏi vùng bình thường", "live-lech-tuyen"),
    ("03-theo-doi-chuyen-bay", "@end", "live-chi-doc"),
    ("04-xu-ly-xung-dot-va-bat-thuong", "Vượt ranh khối", "xl-vuot-ranh"),
    ("04-xu-ly-xung-dot-va-bat-thuong", "Bảng xác nhận ngay trên trang", "xl-dung-cap1"),
    ("04-xu-ly-xung-dot-va-bat-thuong", "Lệnh dừng khối đang hiệu lực", "xl-dung-khoi"),
    ("04-xu-ly-xung-dot-va-bat-thuong", "Mỗi sự cố", "xl-bao-cao-su-co"),
    ("04-xu-ly-xung-dot-va-bat-thuong", "Kích hoạt sẽ huỷ", "xl-nhiem-vu"),
    ("05-suy-giam-he-thong", "RIS-3 hiện", "sg-l1"),
    ("05-suy-giam-he-thong", "L2: các khối", "sg-l2"),
    ("06-ket-thuc-chuyen-va-bao-cao", "Phương tiện tắt động cơ", "kt-ha-canh"),
    ("06-ket-thuc-chuyen-va-bao-cao", "Khối 1 về màu xám", "kt-dong-khoi"),
    ("06-ket-thuc-chuyen-va-bao-cao", "Các nhóm số liệu", "kt-bao-cao"),
    ("06-ket-thuc-chuyen-va-bao-cao", "Có liên kết tải", "kt-da-ky"),
    ("06-ket-thuc-chuyen-va-bao-cao", "Phát 10×", "kt-phat-lai"),
]


def main() -> int:
    src, dst = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
    dst.mkdir(parents=True, exist_ok=True)
    missing = []
    for video, text, name in SHOTS:
        caps = json.loads((src / f"{video}.json").read_text())["captions"]
        if text == "@end":
            t = caps[-1]["b"] - 0.5
        else:
            c = next((c for c in caps if text in c["text"]), None)
            if not c:
                missing.append(f"{video}: {text}")
                continue
            t = max(c["a"] + 0.5, c["b"] - 0.6)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{t:.2f}", "-i", str(src / f"{video}.webm"), "-frames:v", "1",
                        "-q:v", "4", str(dst / f"{name}.jpg")], check=True)
    print("thiếu:", missing or "không")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
