"""Hình học phẳng cục bộ cho giám sát tuân thủ, không cần thư viện GIS khi chạy.

Hành lang dài 55 km quanh vĩ độ 11°B: chiếu phẳng cục bộ theo bán kính cong của ellipsoid WGS84 tại vĩ độ điểm xét
(bán kính kinh tuyến M, bán kính vòng thẳng đứng N). Khoảng cách ngang tới tim tuyến và chiều dài tim tuyến khớp đường
trắc địa WGS84 trong 0,1 m (bài kiểm thử so với pyproj.Geod). Lưới UTM 48N lệch thêm hệ số tỷ lệ 0,1–0,2%.
"""
from __future__ import annotations

import math
from collections.abc import Sequence

R_EARTH = 6_371_008.8
_A, _E2 = 6_378_137.0, 6.69437999014e-3  # WGS84
Pt = tuple[float, float]  # (lon, lat), độ


def scale(lat0: float) -> tuple[float, float]:
    """Mét trên một độ kinh, một độ vĩ tại vĩ độ lat0."""
    s = math.sin(math.radians(lat0))
    w = 1.0 - _E2 * s * s
    n, m = _A / math.sqrt(w), _A * (1.0 - _E2) / w ** 1.5
    return math.radians(1.0) * n * math.cos(math.radians(lat0)), math.radians(1.0) * m


def _xy(lon: float, lat: float, lat0: float) -> tuple[float, float]:
    kx, ky = scale(lat0)
    return lon * kx, lat * ky


def distance_m(a: Pt, b: Pt) -> float:
    """Khoảng cách trên ellipsoid WGS84, chiếu cục bộ tại vĩ độ giữa (sai < 0,01% với khoảng cách dưới 100 km)."""
    kx, ky = scale((a[1] + b[1]) / 2.0)
    return math.hypot((b[0] - a[0]) * kx, (b[1] - a[1]) * ky)


class Polyline:
    """Tim tuyến: khoảng cách ngang tới tim tuyến và vị trí Km dọc tuyến."""

    def __init__(self, coords: Sequence[Sequence[float]], nominal_length_m: float | None = None):
        """`nominal_length_m`: chiều dài công bố (Km đặc tả đo trên UTM 48N); vị trí dọc tuyến co giãn theo đó để mốc Km
        của ràng buộc (ví dụ Km 34,00) khớp với đặc tả."""
        self.pts = [(float(c[0]), float(c[1])) for c in coords]
        cum = [0.0]
        for a, b in zip(self.pts, self.pts[1:]):
            cum.append(cum[-1] + distance_m(a, b))
        k = nominal_length_m / cum[-1] if nominal_length_m and cum[-1] else 1.0
        self.cum = [c * k for c in cum]

    @property
    def length_m(self) -> float:
        return self.cum[-1]

    def project(self, p: Pt) -> tuple[float, float]:
        """Trả (khoảng cách ngang tới tim tuyến, Km dọc tuyến tại chân đường vuông góc), mét."""
        best = (math.inf, 0.0)
        for i, (a, b) in enumerate(zip(self.pts, self.pts[1:])):
            lat0 = p[1]
            ax, ay = _xy(*a, lat0)
            bx, by = _xy(*b, lat0)
            px, py = _xy(*p, lat0)
            dx, dy = bx - ax, by - ay
            seg2 = dx * dx + dy * dy
            t = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
            cx, cy = ax + t * dx, ay + t * dy
            d = math.hypot(px - cx, py - cy)
            if d < best[0]:
                best = (d, self.cum[i] + t * (self.cum[i + 1] - self.cum[i]))
        return best


def in_ring(p: Pt, ring: Sequence[Sequence[float]]) -> bool:
    """Điểm trong vòng đa giác (tia ngang), toạ độ (lon, lat)."""
    x, y = p
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, list(ring[1:]) + [ring[0]]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def in_polygon(p: Pt, geometry: dict) -> bool:
    if geometry["type"] == "Polygon":
        polys = [geometry["coordinates"]]
    elif geometry["type"] == "MultiPolygon":
        polys = geometry["coordinates"]
    else:
        return False
    return any(in_ring(p, poly[0]) and not any(in_ring(p, h) for h in poly[1:]) for poly in polys)


def distance_to_ring_m(p: Pt, ring: Sequence[Sequence[float]]) -> float:
    """Khoảng cách tới cạnh gần nhất của vòng (dương), mét."""
    return Polyline(list(ring) + ([ring[0]] if tuple(ring[0]) != tuple(ring[-1]) else [])).project(p)[0]


def nearest_on_ring(p: Pt, ring: Sequence[Sequence[float]]) -> tuple[float, Pt]:
    """(khoảng cách, điểm gần nhất trên cạnh vòng) tới p, mét và (lon, lat)."""
    lat0 = p[1]
    kx, ky = scale(lat0)
    px, py = p[0] * kx, p[1] * ky
    pts = list(ring) + ([ring[0]] if tuple(ring[0]) != tuple(ring[-1]) else [])
    best = (math.inf, (p[0], p[1]))
    for a, b in zip(pts, pts[1:]):
        ax, ay, bx, by = a[0] * kx, a[1] * ky, b[0] * kx, b[1] * ky
        dx, dy = bx - ax, by - ay
        seg2 = dx * dx + dy * dy
        t = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / seg2))
        cx, cy = ax + t * dx, ay + t * dy
        d = math.hypot(px - cx, py - cy)
        if d < best[0]:
            best = (d, (cx / kx, cy / ky))
    return best


def bearing_deg(a: Pt, b: Pt) -> float:
    """Hướng từ a tới b (độ, 0 = Bắc, theo chiều kim đồng hồ), trên mặt phẳng cục bộ: đủ cho khoảng cách vài chục km."""
    lat0 = (a[1] + b[1]) / 2
    ax, ay = _xy(a[0], a[1], lat0)
    bx, by = _xy(b[0], b[1], lat0)
    return (math.degrees(math.atan2(bx - ax, by - ay)) + 360.0) % 360.0


def inset_ring(ring: Sequence[Sequence[float]], d_m: float) -> list[tuple[float, float]]:
    """Co vòng đa giác lồi hoặc gần lồi vào trong `d_m` mét (dời từng cạnh vào trong rồi lấy giao điểm cạnh kề).

    Dùng cho ý định bay F3548: hai khối liền nhau chung cạnh nên ý định của khối phải co vào trong (bước 1: ≥50 m) để
    bay hai khối cùng lúc không bị coi là chồng lấn. Trả vòng không lặp điểm cuối, toạ độ (lon, lat)."""
    pts = [tuple(p[:2]) for p in ring]
    pts = [p for i, p in enumerate(pts) if i == 0 or p != pts[i - 1]]  # bỏ điểm lặp liền nhau (cạnh dài 0)
    if pts[0] == pts[-1]:
        pts = pts[:-1]
    lat0 = sum(p[1] for p in pts) / len(pts)
    kx, ky = scale(lat0)
    xy = [(p[0] * kx, p[1] * ky) for p in pts]
    area2 = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]))
    sgn = 1.0 if area2 > 0 else -1.0  # ngược kim đồng hồ: pháp tuyến trong nằm bên trái cạnh
    lines = []
    for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]):
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        nx, ny = -dy / L * sgn, dx / L * sgn
        lines.append(((x1 + nx * d_m, y1 + ny * d_m), (dx, dy)))
    out = []
    for i in range(len(lines)):
        (p1, d1), (p2, d2) = lines[i - 1], lines[i]
        den = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(den) < 1e-9:  # hai cạnh thẳng hàng: điểm dời
            x, y = p2
        else:
            t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
            x, y = p1[0] + t * d1[0], p1[1] + t * d1[1]
        out.append((x / kx, y / ky))
    return out


# ---------- đa giác tự do (bay khu vực ngoài hành lang) ----------

def open_ring(ring: Sequence[Sequence[float]]) -> list[Pt]:
    """Vòng không lặp điểm cuối, bỏ điểm lặp liền nhau."""
    pts: list[Pt] = []
    for c in ring:
        p = (float(c[0]), float(c[1]))
        if not pts or p != pts[-1]:
            pts.append(p)
    if len(pts) > 1 and pts[0] == pts[-1]:
        pts.pop()
    return pts


def outer_ring(geometry: dict) -> list[Pt]:
    """Vòng ngoài (mở) của Polygon, hoặc của đa giác đầu tiên trong MultiPolygon."""
    ring = geometry["coordinates"][0] if geometry["type"] == "Polygon" else geometry["coordinates"][0][0]
    return open_ring(ring)


def _local(pts: Sequence[Pt], lat0: float) -> list[tuple[float, float]]:
    kx, ky = scale(lat0)
    return [(p[0] * kx, p[1] * ky) for p in pts]


def ring_area_m2(ring: Sequence[Sequence[float]]) -> float:
    pts = open_ring(ring)
    if len(pts) < 3:
        return 0.0
    xy = _local(pts, sum(p[1] for p in pts) / len(pts))
    return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]))) / 2.0


def ring_centroid(ring: Sequence[Sequence[float]]) -> Pt:
    """Trọng tâm diện tích (lon, lat); vòng suy biến thì lấy trung bình đỉnh."""
    pts = open_ring(ring)
    a = cx = cy = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        c = x1 * y2 - x2 * y1
        a, cx, cy = a + c, cx + (x1 + x2) * c, cy + (y1 + y2) * c
    if abs(a) < 1e-15:
        return sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
    return cx / (3 * a), cy / (3 * a)


def ring_span_m(ring: Sequence[Sequence[float]]) -> float:
    """Khoảng cách lớn nhất giữa hai đỉnh (kích thước lớn nhất của vùng), mét."""
    pts = open_ring(ring)
    return max((distance_m(a, b) for i, a in enumerate(pts) for b in pts[i + 1:]), default=0.0)


def _orient(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_seg(a, b, p) -> bool:
    return min(a[0], b[0]) - 1e-12 <= p[0] <= max(a[0], b[0]) + 1e-12 and min(a[1], b[1]) - 1e-12 <= p[1] <= max(a[1], b[1]) + 1e-12


def segments_intersect(a, b, c, d) -> bool:
    o1, o2, o3, o4 = _orient(a, b, c), _orient(a, b, d), _orient(c, d, a), _orient(c, d, b)
    if ((o1 > 0) != (o2 > 0)) and ((o3 > 0) != (o4 > 0)) and o1 and o2 and o3 and o4:
        return True
    return ((o1 == 0 and _on_seg(a, b, c)) or (o2 == 0 and _on_seg(a, b, d)) or (o3 == 0 and _on_seg(c, d, a))
            or (o4 == 0 and _on_seg(c, d, b)))


def ring_self_intersects(ring: Sequence[Sequence[float]]) -> bool:
    """Hai cạnh không kề nhau cắt nhau (vòng "hình số 8"): đa giác không hợp lệ."""
    pts = open_ring(ring)
    n = len(pts)
    edges = [(pts[i], pts[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            if segments_intersect(*edges[i], *edges[j]):
                return True
    return False


def rings_intersect(r1: Sequence[Sequence[float]], r2: Sequence[Sequence[float]]) -> bool:
    """Hai vùng đa giác (vòng ngoài) có phần chung, kể cả chạm cạnh hoặc vùng này nằm trọn trong vùng kia."""
    a, b = open_ring(r1), open_ring(r2)
    ea = list(zip(a, a[1:] + a[:1]))
    eb = list(zip(b, b[1:] + b[:1]))
    if any(segments_intersect(p, q, r, s) for p, q in ea for r, s in eb):
        return True
    return in_ring(a[0], b) or in_ring(b[0], a)


def line_crosses_ring(line: Sequence[Sequence[float]], ring: Sequence[Sequence[float]]) -> bool:
    """Đường gấp khúc cắt cạnh vùng hoặc có đỉnh nằm trong vùng."""
    r = open_ring(ring)
    er = list(zip(r, r[1:] + r[:1]))
    pts = [(float(c[0]), float(c[1])) for c in line]
    if any(in_ring(p, r) for p in pts):
        return True
    return any(segments_intersect(p, q, a, b) for p, q in zip(pts, pts[1:]) for a, b in er)


def ring_distance_m(r1: Sequence[Sequence[float]], r2: Sequence[Sequence[float]]) -> float:
    """Khoảng cách ngang nhỏ nhất giữa hai vùng; 0 nếu giao nhau."""
    if rings_intersect(r1, r2):
        return 0.0
    a, b = open_ring(r1), open_ring(r2)
    return min(min(nearest_on_ring(p, b)[0] for p in a), min(nearest_on_ring(p, a)[0] for p in b))


def circle_ring(center: Pt, radius_m: float, n: int = 36) -> list[Pt]:
    """Vòng đa giác n đỉnh ngoại tiếp đường tròn tâm `center` bán kính `radius_m` (bao trọn đường tròn), vòng đóng."""
    kx, ky = scale(center[1])
    r = radius_m / math.cos(math.pi / n)  # cạnh đa giác tiếp xúc đường tròn: không cắt bớt vùng khách xin
    pts = [(center[0] + r * math.sin(2 * math.pi * i / n) / kx, center[1] + r * math.cos(2 * math.pi * i / n) / ky)
           for i in range(n)]
    return [*pts, pts[0]]


def side_of_line(p: Pt, a: Pt, b: Pt) -> float:
    """Dương: p bên trái đường a→b; âm: bên phải; 0: thẳng hàng (trên mặt phẳng cục bộ)."""
    lat0 = (a[1] + b[1]) / 2
    (ax, ay), (bx, by), (px, py) = _local([a, b, p], lat0)
    return (bx - ax) * (py - ay) - (by - ay) * (px - ax)


def along_t(p: Pt, a: Pt, b: Pt) -> float:
    """Vị trí chân đường vuông góc từ p xuống đường a→b: 0 tại a, 1 tại b (ngoài đoạn thì < 0 hoặc > 1)."""
    lat0 = (a[1] + b[1]) / 2
    (ax, ay), (bx, by), (px, py) = _local([a, b, p], lat0)
    L2 = (bx - ax) ** 2 + (by - ay) ** 2
    return 0.0 if L2 == 0 else ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / L2


def _proper_cross(a, b, c, d) -> bool:
    o1, o2, o3, o4 = _orient(a, b, c), _orient(a, b, d), _orient(c, d, a), _orient(c, d, b)
    return o1 * o2 < 0 and o3 * o4 < 0


def ring_within(inner: Sequence[Sequence[float]], outer: Sequence[Sequence[float]], tol_m: float = 1.0) -> bool:
    """Vùng `inner` nằm trọn trong `outer` (chạm cạnh trong `tol_m` mét vẫn tính là trong)."""
    a, b = open_ring(inner), open_ring(outer)
    for p in a:
        if not in_ring(p, b) and nearest_on_ring(p, b)[0] > tol_m:
            return False
    ea, eb = list(zip(a, a[1:] + a[:1])), list(zip(b, b[1:] + b[:1]))
    return not any(_proper_cross(p, q, r, s) for p, q in ea for r, s in eb)
