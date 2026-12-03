"""Giao nhau của Volume4D (utm.yaml): thời gian, độ cao W84, đa giác hoặc hình tròn trên mặt phẳng cục bộ.

Không cần thư viện hình học ngoài: hai đa giác giao nhau khi có cạnh cắt nhau hoặc một đa giác chứa đỉnh của đa giác kia.
Hình tròn đổi thành đa giác 32 đỉnh ngoại tiếp (hơi lớn hơn hình tròn, nên chỉ có thể báo thừa, không báo thiếu).
"""
from __future__ import annotations

import datetime as dt
import math

from b1 import geo

_N = 32


def _time(t: dict | None) -> dt.datetime | None:
    if not t:
        return None
    return dt.datetime.fromisoformat(t["value"].replace("Z", "+00:00"))


def _alt(a: dict | None, default: float) -> float:
    if not a:
        return default
    v = float(a["value"])
    return v * 0.3048 if a.get("units") == "FT" else v


def _ring_m(volume: dict, kx: float, ky: float) -> list[tuple[float, float]]:
    if volume.get("outline_polygon"):
        return [(p["lng"] * kx, p["lat"] * ky) for p in volume["outline_polygon"]["vertices"]]
    c = volume["outline_circle"]
    r = float(c["radius"]["value"]) * (0.3048 if c["radius"].get("units") == "FT" else 1.0) / math.cos(math.pi / _N)
    cx, cy = c["center"]["lng"] * kx, c["center"]["lat"] * ky
    return [(cx + r * math.cos(2 * math.pi * i / _N), cy + r * math.sin(2 * math.pi * i / _N)) for i in range(_N)]


def _lat_of(volume: dict) -> float:
    if volume.get("outline_polygon"):
        v = volume["outline_polygon"]["vertices"]
        return sum(p["lat"] for p in v) / len(v)
    return volume["outline_circle"]["center"]["lat"]


def _cross(o, a, b) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _seg_hit(p1, p2, q1, q2) -> bool:
    d1, d2, d3, d4 = _cross(q1, q2, p1), _cross(q1, q2, p2), _cross(p1, p2, q1), _cross(p1, p2, q2)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 and d2 and d3 and d4:
        return True

    def on(a, b, c, d):  # c thẳng hàng với ab và nằm trong đoạn
        return d == 0 and min(a[0], b[0]) <= c[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= c[1] <= max(a[1], b[1])
    return on(q1, q2, p1, d1) or on(q1, q2, p2, d2) or on(p1, p2, q1, d3) or on(p1, p2, q2, d4)


def _inside(p, ring) -> bool:
    x, y, hit = p[0], p[1], False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def rings_intersect(a: list, b: list) -> bool:
    ea, eb = list(zip(a, a[1:] + a[:1])), list(zip(b, b[1:] + b[:1]))
    if any(_seg_hit(p1, p2, q1, q2) for p1, p2 in ea for q1, q2 in eb):
        return True
    return _inside(a[0], b) or _inside(b[0], a)


def intersects(a: dict, b: dict) -> bool:
    """Hai Volume4D có chung một điểm không gian và thời gian (biên chạm nhau tính là giao)."""
    ta0, ta1, tb0, tb1 = _time(a.get("time_start")), _time(a.get("time_end")), _time(b.get("time_start")), _time(b.get("time_end"))
    if ta0 and tb1 and ta0 > tb1 or tb0 and ta1 and tb0 > ta1:
        return False
    va, vb = a["volume"], b["volume"]
    if _alt(va.get("altitude_lower"), -1e9) > _alt(vb.get("altitude_upper"), 1e9) or \
            _alt(vb.get("altitude_lower"), -1e9) > _alt(va.get("altitude_upper"), 1e9):
        return False
    kx, ky = geo.scale((_lat_of(va) + _lat_of(vb)) / 2)
    return rings_intersect(_ring_m(va, kx, ky), _ring_m(vb, kx, ky))


def any_intersect(xs: list[dict], ys: list[dict]) -> bool:
    return any(intersects(a, b) for a in xs for b in ys)
