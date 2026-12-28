"""Bay khu vực ngoài hành lang (module b1.area).

Áp dụng cho phương tiện không bị giới hạn vận hành trong phạm vi hành lang. Khác với bay trong hành lang (khối cố định, 4 khung
2 giờ mỗi ngày), khách hàng khai **phạm vi** (đa giác GeoJSON hoặc tâm + bán kính, sàn và trần so với mặt đất) và **thời gian**
(một hoặc nhiều khung giờ tự chọn) ngay trong bước đăng ký và đặt lịch.

Thừa kế nền tảng sẵn có, không làm lại:
- **Hồ sơ, số thứ tự, kỳ xếp lịch:** yêu cầu là một `scheduling.flight_request` loại `area`; kiểm hồ sơ (F-01), số tạm và giữ
  chỗ, kỳ xếp lịch 16:00, thứ tự xét (nhóm ưu tiên → quyền đặt lại → hạng khách → số thứ tự), xác nhận lần cuối T − 3, nhắc việc,
  thông báo, nhật ký truy vết đều dùng chung với bay hành lang. Số chính thức dạng KV-YYYYMMDD-NNNN.
- **Vùng trời:** khi được xếp lịch, vùng thành một khối loại `area` (mã KV-xxxxxxxx) trong `airspace.block`. Từ đó kế hoạch
  kích hoạt, gói dữ liệu hiệp đồng (văn bản, GeoJSON, ED-269), kích hoạt, rào địa lý, cho phép cất cánh (F-04), ý định bay
  F3548 và ISA Remote ID F3411 qua DSS, giám sát tuân thủ, thang dừng, hồ sơ chuyến đều chạy như với khối hành lang.
- **Giám sát:** bỏ quy tắc lệch tim tuyến; ranh, sắp chạm ranh, trần theo vùng khách khai. Không khoá theo mất trạm RIS (vùng
  ngoài hành lang dựa vào Network Remote ID và telemetry qua mạng di động, Đặc tả Mục 2.3).

Kiểm khi nộp: đa giác hợp lệ, diện tích và kích thước tối đa, tầng độ cao, độ dài và giờ khung bay, ranh giới tỉnh (nếu nạp
`area_bounds.geojson`), rào địa lý cứng, ràng buộc cấm bay, trần bao vùng trời. Kiểm khi xếp lịch: tách biệt 4 chiều với mọi
chuyến đã xếp (hành lang và khu vực), nhiệm vụ an ninh – quốc phòng trên khối hành lang chạm vùng, số chuyến khu vực đồng thời.
"""
from __future__ import annotations

import datetime as dt
import json
import pathlib
import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from b1 import geo
from b1.airspace.models import AREA_PREFIX, is_area_block
from b1.area.models import OperatingArea
from b1.audit.service import Actor, AuditService
from b1.registry.service import Missing
from b1.scheduling.calendar import TZ, Params
from b1.scheduling.models import RequestItem
from b1.scheduling.service import ItemIn, RequestError


@dataclass
class Window:
    starts_at: dt.datetime
    ends_at: dt.datetime


@dataclass
class AreaSpec:
    """Phạm vi và thời gian khách khai. Đúng một trong `geometry` (GeoJSON Polygon) hoặc `center` + `radius_m`."""
    name: str
    floor_m: float
    ceiling_m: float
    windows: list[Window]
    geometry: dict | None = None
    center: tuple[float, float] | None = None  # (lon, lat)
    radius_m: float | None = None

    def declared(self) -> dict:
        if self.geometry is not None:
            return {"geometry": self.geometry}
        return {"circle": {"center": list(self.center or ()), "radius_m": self.radius_m}}


@dataclass
class Check:
    ok: bool
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    polygon: dict | None = None
    area_m2: float = 0.0
    span_m: float = 0.0
    touches: list[dict] = field(default_factory=list)  # ràng buộc, khối hành lang, lớp tham chiếu chạm vùng

    def as_dict(self) -> dict:
        return {"ok": self.ok, "problems": self.problems, "warnings": self.warnings, "polygon": self.polygon,
                "area_km2": round(self.area_m2 / 1e6, 4), "span_km": round(self.span_m / 1000, 3), "touches": self.touches}


@dataclass
class Volume:
    ring: list
    floor_agl: float
    ceiling_agl: float


def _ccw_closed(ring: list) -> list[list[float]]:
    pts = geo.open_ring(ring)
    a2 = sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]))
    if a2 < 0:
        pts.reverse()
    out = [[round(x, 7), round(y, 7)] for x, y in pts]
    return [*out, out[0]]


def _beyond_points(a: geo.Pt, b: geo.Pt, side: float, d_m: float = 100.0) -> list[geo.Pt]:
    """Điểm cách đoạn rào a→b `d_m` mét về phía cấm (ngược phía hành lang), dọc theo đoạn: vùng chứa điểm nào là vượt rào."""
    kx, ky = geo.scale((a[1] + b[1]) / 2)
    dx, dy = (b[0] - a[0]) * kx, (b[1] - a[1]) * ky
    n = (dx * dx + dy * dy) ** 0.5 or 1.0
    sgn = -1.0 if side > 0 else 1.0  # trái đường là dương: phía cấm là phía ngược dấu với hành lang
    nx, ny = -dy / n * sgn, dx / n * sgn
    return [(a[0] + (b[0] - a[0]) * f + nx * d_m / kx, a[1] + (b[1] - a[1]) * f + ny * d_m / ky) for f in (0.1, 0.3, 0.5, 0.7, 0.9)]


def _hm(s: str) -> dt.time:
    h, m = (int(x) for x in s.split(":"))
    return dt.time(h, m)


class AreaService:
    def __init__(self, sm: sessionmaker[Session], settings, *, airspace, scheduling, audit: AuditService):
        self.sm, self.s, self.airspace, self.scheduling, self.audit = sm, settings, airspace, scheduling, audit
        self.registry = scheduling.registry
        self.bounds = self._load_bounds(settings.corridor_dir)

    @staticmethod
    def _load_bounds(corridor_dir) -> list[dict]:
        """Ranh giới được phép khai vùng (ví dụ địa giới tỉnh Tây Ninh), tuỳ chọn: config/corridor/area_bounds.geojson."""
        d = pathlib.Path(corridor_dir)
        if not d.is_absolute() and not d.exists():
            d = pathlib.Path(__file__).resolve().parents[2] / d
        f = d / "area_bounds.geojson"
        if not f.exists():
            return []
        return [x["geometry"] for x in json.loads(f.read_text(encoding="utf-8"))["features"]
                if x.get("geometry", {}).get("type") in ("Polygon", "MultiPolygon")]

    # ---------- độ cao ----------

    def _agl(self, value: float, ref: str) -> float:
        """Đổi về so với mặt đất bằng độ cao địa hình một giá trị (tạm, như USS hành lang) để so tầng giữa các vùng."""
        if ref == "AGL":
            return value
        if ref in ("AMSL", "MSL"):
            return value - self.s.terrain_elev_m
        return value - self.s.terrain_elev_m - self.s.geoid_undulation_m  # W84

    # ---------- kiểm phạm vi, thời gian ----------

    def _polygon(self, spec: AreaSpec, p: Params, problems: list[str]) -> list | None:
        if (spec.geometry is None) == (spec.center is None):
            problems.append("khai đúng một trong hai: đa giác (geometry) hoặc tâm + bán kính (circle)")
            return None
        if spec.center is not None:
            lon, lat = spec.center
            r = spec.radius_m or 0
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                problems.append("tâm vùng phải là [kinh độ, vĩ độ] WGS84")
                return None
            if r < p.area_min_radius_m:
                problems.append(f"bán kính tối thiểu {p.area_min_radius_m:g} m")
                return None
            return geo.circle_ring((lon, lat), r)
        g = spec.geometry
        if not isinstance(g, dict) or g.get("type") != "Polygon" or not g.get("coordinates"):
            problems.append("vùng bay phải là GeoJSON Polygon")
            return None
        if len(g["coordinates"]) > 1:
            problems.append("vùng bay không được có lỗ (chỉ một vòng ngoài)")
            return None
        try:
            ring = [(float(c[0]), float(c[1])) for c in g["coordinates"][0]]
        except (TypeError, ValueError, IndexError):
            problems.append("toạ độ đa giác phải là [kinh độ, vĩ độ]")
            return None
        if any(not (-180 <= x <= 180 and -90 <= y <= 90) for x, y in ring):
            problems.append("toạ độ đa giác ngoài phạm vi WGS84 (kinh độ trước, vĩ độ sau)")
            return None
        pts = geo.open_ring(ring)
        if len(pts) < 3:
            problems.append("đa giác cần ít nhất 3 đỉnh khác nhau")
            return None
        if len(pts) > p.area_max_vertices:
            problems.append(f"đa giác tối đa {p.area_max_vertices} đỉnh")
            return None
        if geo.ring_self_intersects(pts):
            problems.append("đa giác tự cắt (các cạnh cắt nhau)")
            return None
        return [*pts, pts[0]]

    def _windows(self, spec: AreaSpec, p: Params, now: dt.datetime, problems: list[str]) -> None:
        if not spec.windows:
            problems.append("cần ít nhất một khung giờ bay")
            return
        today = now.astimezone(TZ).date()
        open_t, close_t = _hm(p.area_hours[0]), _hm(p.area_hours[1])
        ws = sorted(spec.windows, key=lambda w: w.starts_at)
        for w in ws:
            if w.starts_at.tzinfo is None or w.ends_at.tzinfo is None:
                problems.append("giờ bay phải ghi múi giờ (RFC 3339)")
                return
            ls, le = w.starts_at.astimezone(TZ), w.ends_at.astimezone(TZ)
            mins = (w.ends_at - w.starts_at).total_seconds() / 60
            label = f"{ls:%d/%m/%Y %H:%M}–{le:%H:%M}"
            if mins < p.area_min_minutes:
                problems.append(f"khung {label}: tối thiểu {p.area_min_minutes} phút")
            elif mins > p.area_max_hours * 60:
                problems.append(f"khung {label}: tối đa {p.area_max_hours:g} giờ")
            if ls.date() != le.date() or ls.time() < open_t or le.time() > close_t:
                problems.append(f"khung {label}: phải nằm trong giờ khai thác {p.area_hours[0]}–{p.area_hours[1]} một ngày")
            if ls.date() <= today or (ls.date() - today).days > p.booking_window_days:
                problems.append(f"khung {label}: ngày bay phải từ ngày mai đến {p.booking_window_days} ngày tới")
        for a, b in zip(ws, ws[1:]):
            if b.starts_at < a.ends_at:
                problems.append("các khung giờ bay chồng lên nhau")
                break

    def _corridor_ref(self) -> geo.Pt | None:
        rings = [geo.outer_ring(b["geometry"]) for b in self.airspace.block_extents().values() if b.get("kind") != "area"]
        if not rings:
            return None
        cs = [geo.ring_centroid(r) for r in rings]
        return sum(c[0] for c in cs) / len(cs), sum(c[1] for c in cs) / len(cs)

    def _constraints(self, ring: list, spec: AreaSpec, out: Check) -> None:
        pts = geo.open_ring(ring)
        ref = self._corridor_ref()
        ceiling_amsl = spec.ceiling_m + self.s.terrain_elev_m
        for c in self.airspace.constraint_rows():
            g, props = c["geometry"], c["properties"]
            restr = props.get("restriction")
            if c["kind"] == "hard_geofence":
                if not g:
                    continue
                line = g["coordinates"] if g["type"] == "LineString" else None
                if line is None:
                    if geo.rings_intersect(geo.outer_ring(g), pts):
                        out.problems.append(f"vùng chạm rào địa lý cứng {c['name']}")
                        out.touches.append({"id": c["id"], "kind": c["kind"], "name": c["name"]})
                    continue
                crosses = geo.line_crosses_ring(line, pts)
                beyond = False
                if restr == "PROHIBITED_BEYOND" and ref is not None:
                    a, b = tuple(line[0][:2]), tuple(line[-1][:2])
                    side = geo.side_of_line(ref, a, b)
                    # phía cấm: bên kia đường so với hành lang, trong dải vuông góc với đoạn rào (chưa có dữ liệu biên giới
                    # để xét xa hơn; dải 10 km tính từ biên giới kiểm riêng khi có hình học)
                    beyond = any(geo.side_of_line(q, a, b) * side < 0 and 0.0 <= geo.along_t(q, a, b) <= 1.0 for q in pts)
                    beyond = beyond or any(geo.in_ring(q, pts) for q in _beyond_points(a, b, side))
                if crosses or beyond:
                    out.problems.append(f"vùng vượt rào địa lý cứng {c['name']} (phía cấm bay)")
                    out.touches.append({"id": c["id"], "kind": c["kind"], "name": c["name"]})
                continue
            if c["kind"] == "airspace_constraint" and restr == "PROHIBITED":
                if not g:
                    out.warnings.append(f"chưa kiểm được {c['name']}: chưa có dữ liệu hình học; cán bộ kiểm khi hiệp đồng")
                elif g["type"] in ("Polygon", "MultiPolygon") and geo.rings_intersect(geo.outer_ring(g), pts):
                    out.problems.append(f"vùng chạm vùng cấm bay {c['name']}")
                    out.touches.append({"id": c["id"], "kind": c["kind"], "name": c["name"]})
                continue
            if c["kind"] == "airspace_constraint" and "ceiling" in props and g and g["type"] in ("Polygon", "MultiPolygon"):
                if not geo.rings_intersect(geo.outer_ring(g), pts):
                    continue
                lim = props["ceiling"]
                val = spec.ceiling_m if lim["reference"] == "AGL" else ceiling_amsl
                over = val > lim["value"] if lim.get("inclusive", True) else val >= lim["value"]
                out.touches.append({"id": c["id"], "kind": c["kind"], "name": c["name"], "ceiling": lim})
                if over:
                    out.problems.append(f"trần vùng {spec.ceiling_m:g} m so với mặt đất vượt {c['name']} "
                                        f"({'dưới' if not lim.get('inclusive', True) else 'đến'} {lim['value']:g} m {lim['reference']})")
                continue
            if c["kind"] == "reference_layer" and g:
                hit = (geo.line_crosses_ring(g["coordinates"], pts) if g["type"] == "LineString"
                       else g["type"] in ("Polygon", "MultiPolygon") and geo.rings_intersect(geo.outer_ring(g), pts))
                if hit:
                    out.warnings.append(f"vùng chạm lớp tham chiếu {c['name']}")
                    out.touches.append({"id": c["id"], "kind": c["kind"], "name": c["name"]})
        for bid, b in self.airspace.block_extents().items():
            if b.get("kind") == "area":
                continue
            if geo.rings_intersect(geo.outer_ring(b["geometry"]), pts):
                out.warnings.append(f"vùng chạm {bid} của hành lang: khi xếp lịch không được trùng giờ với chuyến hành lang ở đó")
                out.touches.append({"id": bid, "kind": "corridor_block"})
        if self.bounds:
            if not any(all(geo.in_polygon(q, bnd) for q in pts) for bnd in self.bounds):
                out.problems.append("vùng phải nằm trọn trong ranh giới được phép khai (area_bounds)")
        else:
            out.warnings.append("chưa nạp ranh giới tỉnh (area_bounds.geojson): chưa kiểm vùng nằm trong địa giới")

    def check(self, spec: AreaSpec, now: dt.datetime | None = None) -> Check:
        """Kiểm phạm vi và thời gian khách khai (không ghi gì). Dùng khi nộp và cho nút "Kiểm tra" trên cổng."""
        now = now or dt.datetime.now(dt.timezone.utc)
        p = self.scheduling.params()
        out = Check(ok=False)
        if not p.area_enabled:
            out.problems.append("bay khu vực ngoài hành lang đang tạm dừng nhận yêu cầu")
            return out
        if not spec.name or not spec.name.strip():
            out.problems.append("đặt tên vùng bay (ví dụ: cánh đồng xã ..., khu công nghiệp ...)")
        if spec.floor_m < p.area_floor_min_m:
            out.problems.append(f"sàn tối thiểu {p.area_floor_min_m:g} m so với mặt đất")
        if spec.ceiling_m > p.area_ceiling_max_m:
            out.problems.append(f"trần tối đa {p.area_ceiling_max_m:g} m so với mặt đất")
        if spec.ceiling_m - spec.floor_m < p.area_min_layer_m:
            out.problems.append(f"trần phải cao hơn sàn ít nhất {p.area_min_layer_m:g} m")
        self._windows(spec, p, now, out.problems)
        ring = self._polygon(spec, p, out.problems)
        if ring is not None:
            out.area_m2, out.span_m = geo.ring_area_m2(ring), geo.ring_span_m(ring)
            if out.area_m2 > p.area_max_km2 * 1e6:
                out.problems.append(f"diện tích {out.area_m2 / 1e6:.2f} km² vượt mức tối đa {p.area_max_km2:g} km²")
            if out.span_m > p.area_max_span_km * 1000:
                out.problems.append(f"kích thước lớn nhất {out.span_m / 1000:.2f} km vượt mức tối đa {p.area_max_span_km:g} km")
            out.polygon = {"type": "Polygon", "coordinates": [_ccw_closed(ring)]}
            self._constraints(ring, spec, out)
        out.ok = not out.problems
        return out

    # ---------- đồng bộ với giấy phép bay ----------

    def permit_check(self, aircraft_id: uuid.UUID, polygon: dict, floor_m: float, ceiling_m: float,
                     windows: list[tuple[dt.datetime, dt.datetime]]) -> tuple[list[Missing], bool]:
        """Vùng, trần, giờ bay phải nằm trong phạm vi ghi trên một giấy phép bay (hoặc giấy phép thử nghiệm) đã xác nhận,
        còn hiệu lực trọn khung giờ. Trả (thiếu sót, có vượt phạm vi của giấy phép đã ghi phạm vi hay không)."""
        ring = geo.outer_ring(polygon)
        out: list[Missing] = []
        exceeded = False
        for st, en in windows:
            label = f"{st.astimezone(TZ):%d/%m/%Y %H:%M}–{en.astimezone(TZ):%H:%M}"
            scoped = [d for d in self.registry.permits(aircraft_id, st, en) if d["scope"]]
            if not scoped:
                out.append(Missing("PERMIT_SCOPE", f"{label}: chưa có giấy phép bay còn hiệu lực ghi phạm vi (vùng, trần); "
                                                   "cán bộ ghi phạm vi khi xác nhận giấy phép"))
                continue
            outside = [(why, d) for d in scoped if (why := self._outside_scope(d["scope"], ring, floor_m, ceiling_m, st, en))]
            if len(outside) == len(scoped):
                # Nêu giấy phép gần khớp nhất (bao được vùng, ít điểm vượt nhất) để khách biết sửa gì.
                why, d = min(outside, key=lambda x: (x[0][0].startswith("vùng"), len(x[0]), str(x[1]["number"])))
                out.append(Missing("PERMIT_SCOPE", f"{label}: vượt phạm vi giấy phép {d['number']} ({'; '.join(why)})"))
                exceeded = True
        return out, exceeded

    @staticmethod
    def _outside_scope(sc: dict, ring: list, floor_m: float, ceiling_m: float, st: dt.datetime, en: dt.datetime) -> list[str]:
        why = []
        if not geo.ring_within(ring, geo.outer_ring(sc["area"])):
            why.append("vùng ra ngoài vùng được phép")
        if ceiling_m > sc["ceiling_m"]:
            why.append(f"trần {ceiling_m:g} m > {sc['ceiling_m']:g} m")
        if sc.get("floor_m") is not None and floor_m < sc["floor_m"]:
            why.append(f"sàn {floor_m:g} m < {sc['floor_m']:g} m")
        if sc.get("hours"):
            a, b = (_hm(x) for x in sc["hours"])
            ls, le = st.astimezone(TZ), en.astimezone(TZ)
            if ls.time() < a or le.time() > b or ls.date() != le.date():
                why.append(f"giờ bay ngoài {sc['hours'][0]}–{sc['hours'][1]}")
        return why

    def permit_missing(self, r, items) -> list[Missing]:
        """Móc cho kiểm hồ sơ của dịch vụ xếp lịch (khi nộp, kiểm lại, kỳ xếp lịch, T − 3) với yêu cầu loại area."""
        a = self.by_block(r.block_ids[0])
        if a is None:
            return []
        return self.permit_check(r.aircraft_id, a.geometry, a.floor_m, a.ceiling_m, [(i.starts_at, i.ends_at) for i in items])[0]

    # ---------- nộp yêu cầu ----------

    def submit(self, actor: Actor, customer_id: uuid.UUID, *, aircraft_id: uuid.UUID, pilot_id: uuid.UUID, priority_group: int,
               bvlos: bool, spec: AreaSpec, now: dt.datetime | None = None, priority_basis: str | None = None):
        """Kiểm vùng và giờ, rồi nộp qua dịch vụ xếp lịch (kiểm hồ sơ, cấp số) với một khối KV-… riêng cho vùng."""
        now = now or dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
        chk = self.check(spec, now)
        miss: list[Missing] = []
        if chk.ok:
            miss, exceeded = self.permit_check(aircraft_id, chk.polygon, spec.floor_m, spec.ceiling_m,
                                               [(w.starts_at, w.ends_at) for w in spec.windows])
            if exceeded:  # có giấy phép ghi phạm vi mà khai vượt: từ chối; chưa có phạm vi thì số tạm, chờ bổ sung
                chk.problems += [m.detail for m in miss]
                chk.ok = False
        if not chk.ok:
            self.audit.record(actor, "area.request.submit", "rejected", target_type="customer", target_id=customer_id,
                              detail={"problems": chk.problems, "declared": spec.declared()})
            raise RequestError("; ".join(chk.problems))
        touches = self._touching([Volume(geo.outer_ring(chk.polygon), spec.floor_m, spec.ceiling_m)], self.scheduling.params())
        block_id = f"{AREA_PREFIX}{uuid.uuid4().hex[:8]}"
        items = [ItemIn(w.starts_at.astimezone(TZ).date(), -1, w.starts_at, w.ends_at) for w in spec.windows]
        r, missing = self.scheduling.submit(actor, customer_id, aircraft_id=aircraft_id, pilot_id=pilot_id,
                                            priority_group=priority_group, bvlos=bvlos, block_ids=[block_id], items=items,
                                            now=now, kind="area", extra_missing=miss, priority_basis=priority_basis,
                                            touches=touches)
        with self.sm() as s:
            a = OperatingArea(block_id=block_id, request_id=r.id, customer_id=customer_id, name=spec.name.strip()[:80],
                              geometry=chk.polygon, declared=spec.declared(), floor_m=spec.floor_m, floor_ref="AGL",
                              ceiling_m=spec.ceiling_m, ceiling_ref="AGL", area_m2=chk.area_m2, span_m=chk.span_m,
                              checks={"warnings": chk.warnings, "touches": chk.touches, "checked_at": now.isoformat()})
            s.add(a)
            s.commit()
        self.audit.record(actor, "area.request.submit", target_type="flight_request", target_id=r.id,
                          after={"queue_no": r.queue_no, "block_id": block_id, "area_km2": round(chk.area_m2 / 1e6, 4),
                                 "floor_m": spec.floor_m, "ceiling_m": spec.ceiling_m,
                                 "windows": [[w.starts_at.isoformat(), w.ends_at.isoformat()] for w in spec.windows],
                                 "warnings": chk.warnings})
        return r, missing, chk

    def amend(self, actor: Actor, request_id: uuid.UUID, spec: AreaSpec, now: dt.datetime | None = None):
        """Khách điều chỉnh vùng, trần, giờ bay của yêu cầu chưa được xếp lịch; kiểm lại như khi nộp, kể cả phạm vi giấy phép."""
        now = now or dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
        with self.sm() as s:
            a = s.scalar(select(OperatingArea).where(OperatingArea.request_id == request_id))
        if a is None:
            raise RequestError("không có yêu cầu bay khu vực")
        r = self.scheduling.request(request_id)
        chk = self.check(spec, now)
        if chk.ok:
            miss, exceeded = self.permit_check(r.aircraft_id, chk.polygon, spec.floor_m, spec.ceiling_m,
                                               [(w.starts_at, w.ends_at) for w in spec.windows])
            if exceeded:
                chk.problems += [m.detail for m in miss]
                chk.ok = False
        if not chk.ok:
            self.audit.record(actor, "area.request.amend", "rejected", target_type="flight_request", target_id=request_id,
                              detail={"problems": chk.problems, "declared": spec.declared()})
            raise RequestError("; ".join(chk.problems))
        before = self._out(a)
        items = [ItemIn(w.starts_at.astimezone(TZ).date(), -1, w.starts_at, w.ends_at) for w in spec.windows]
        r = self.scheduling.amend_area(actor, request_id, items, self._touching(
            [Volume(geo.outer_ring(chk.polygon), spec.floor_m, spec.ceiling_m)], self.scheduling.params()))
        with self.sm() as s:
            a = s.get(OperatingArea, a.id, with_for_update=True)
            a.name, a.geometry, a.declared = spec.name.strip()[:80], chk.polygon, spec.declared()
            a.floor_m, a.ceiling_m, a.area_m2, a.span_m = spec.floor_m, spec.ceiling_m, chk.area_m2, chk.span_m
            a.checks = {"warnings": chk.warnings, "touches": chk.touches, "checked_at": now.isoformat()}
            s.commit()
            after = self._out(a)
        self.audit.record(actor, "area.request.amend", target_type="flight_request", target_id=request_id,
                          before={k: before[k] for k in ("name", "geometry", "floor_m", "ceiling_m")},
                          after={k: after[k] for k in ("name", "geometry", "floor_m", "ceiling_m")})
        return r, chk

    # ---------- tra cứu ----------

    @staticmethod
    def _out(a: OperatingArea) -> dict:
        return {"block_id": a.block_id, "name": a.name, "geometry": a.geometry, "declared": a.declared, "floor_m": a.floor_m,
                "floor_ref": a.floor_ref, "ceiling_m": a.ceiling_m, "ceiling_ref": a.ceiling_ref,
                "area_km2": round(a.area_m2 / 1e6, 4), "span_km": round(a.span_m / 1000, 3), "checks": a.checks}

    def for_request(self, request_id: uuid.UUID) -> dict | None:
        with self.sm() as s:
            a = s.scalar(select(OperatingArea).where(OperatingArea.request_id == request_id))
            return None if a is None else self._out(a)

    def by_block(self, block_id: str) -> OperatingArea | None:
        with self.sm() as s:
            return s.scalar(select(OperatingArea).where(OperatingArea.block_id == block_id))

    # ---------- tách biệt khi xếp lịch ----------

    def volume(self, block_id: str) -> Volume | None:
        if is_area_block(block_id):
            a = self.by_block(block_id)
            if a is None:
                return None
            return Volume(geo.outer_ring(a.geometry), self._agl(a.floor_m, a.floor_ref), self._agl(a.ceiling_m, a.ceiling_ref))
        b = self.airspace.block_extents().get(block_id)
        if b is None:
            return None
        return Volume(geo.outer_ring(b["geometry"]), self._agl(b["floor_m"], b["floor_ref"]), self._agl(b["ceiling_m"], b["ceiling_ref"]))

    def separated(self, a: Volume, b: Volume, p: Params) -> bool:
        """Hai vùng tách biệt: tầng cách nhau ít nhất area_vertical_sep_m, hoặc ranh ngang cách nhau ít nhất area_separation_m."""
        if a.floor_agl >= b.ceiling_agl + p.area_vertical_sep_m or b.floor_agl >= a.ceiling_agl + p.area_vertical_sep_m:
            return True
        return geo.ring_distance_m(a.ring, b.ring) >= p.area_separation_m

    def conflict(self, block_ids: list[str], start: dt.datetime, end: dt.datetime, placed: list[dict],
                 p: Params | None = None) -> str | None:
        """Số thứ tự của chuyến đã xếp trùng giờ và không tách biệt với vùng của `block_ids`, hoặc None."""
        p = p or self.scheduling.params()
        mine = [v for v in (self.volume(b) for b in block_ids) if v is not None]
        for x in placed:
            if not (x["starts_at"] < end and x["ends_at"] > start):
                continue
            for v in (self.volume(b) for b in x["block_ids"]):
                if v is not None and any(not self.separated(m, v, p) for m in mine):
                    return x["queue_no"]
        return None

    def busy(self, polygon: dict, floor_m: float, ceiling_m: float, windows: list[tuple[dt.datetime, dt.datetime]]) -> list[dict]:
        """Chuyến đã xếp (hành lang hoặc khu vực) trùng giờ và không tách biệt với vùng đang khai: gợi ý chọn vùng, giờ khác.
        Kỳ xếp lịch vẫn xét lại theo thứ tự ưu tiên."""
        p = self.scheduling.params()
        mine = Volume(geo.outer_ring(polygon), floor_m, ceiling_m)
        out = []
        for st, en in windows:
            for f in self.scheduling.ops.flights_between(st, en, ("scheduled", "cleared", "suspended", "airborne")):
                for bid in f["block_ids"]:
                    v = self.volume(bid)
                    if v is not None and not self.separated(mine, v, p):
                        out.append({"queue_no": f["queue_no"], "block_id": bid, "starts_at": f["starts_at"], "ends_at": f["ends_at"]})
                        break
        return out

    def corridor_blocks_touching(self, block_ids: list[str], p: Params | None = None) -> list[str]:
        """Khối hành lang không tách biệt với vùng bay khu vực (để xét nhiệm vụ an ninh – quốc phòng và hạn mức tuần trên khối đó)."""
        return self._touching([v for v in (self.volume(b) for b in block_ids if is_area_block(b)) if v is not None],
                              p or self.scheduling.params())

    def _touching(self, mine: list[Volume], p: Params) -> list[str]:
        out = []
        for bid, b in self.airspace.block_extents().items():
            if b.get("kind") == "area":
                continue
            v = self.volume(bid)
            if v is not None and any(not self.separated(m, v, p) for m in mine):
                out.append(bid)
        return sorted(out)

    def area_blocks_touching(self, corridor_block_ids: list[str]) -> list[str]:
        """Vùng bay khu vực đang còn hiệu lực chạm các khối hành lang (thang dừng, nhiệm vụ trên khối đó áp cả vùng này)."""
        p = self.scheduling.params()
        ext = self.airspace.block_extents()
        theirs = [v for v in (self.volume(b) for b in corridor_block_ids) if v is not None]
        out = []
        for bid, b in ext.items():
            if b.get("kind") != "area":
                continue
            v = self.volume(bid)
            if v is not None and any(not self.separated(v, t, p) for t in theirs):
                out.append(bid)
        return sorted(out)

    def quota_problems(self, customer_id: uuid.UUID, polygon: dict, spec: AreaSpec) -> list[str]:
        """Khách sẽ vượt mức khung mỗi tuần trên khối hành lang mà vùng chạm (báo trước khi nộp; nộp và xếp lịch kiểm lại)."""
        p = self.scheduling.params()
        touches = self._touching([Volume(geo.outer_ring(polygon), spec.floor_m, spec.ceiling_m)], p)
        its = [RequestItem(day=w.starts_at.astimezone(TZ).date(), slot=-1, starts_at=w.starts_at, ends_at=w.ends_at) for w in spec.windows]
        with self.sm() as s:
            return self.scheduling.quota_problems(s, customer_id, "area", touches, its, p)

    def materialize(self, actor: Actor, block_id: str, start: dt.datetime, end: dt.datetime) -> None:
        """Vùng vừa được xếp lịch: tạo (hoặc nới khung hiệu lực của) khối loại area trong dịch vụ vùng trời."""
        a = self.by_block(block_id)
        if a is None:
            raise ValueError(f"không có vùng {block_id}")
        cur = self.airspace.area_block(block_id)
        vf = min(start, cur["valid_from"]) if cur and cur["valid_from"] else start
        vt = max(end, cur["valid_to"]) if cur and cur["valid_to"] else end
        ring = geo.outer_ring(a.geometry)
        c = geo.ring_centroid(ring)
        km = round(self._centerline_km(c), 3)
        self.airspace.upsert_area_block(actor, block_id, name=a.name, geometry=a.geometry, floor_m=a.floor_m, floor_ref=a.floor_ref,
                                        ceiling_m=a.ceiling_m, ceiling_ref=a.ceiling_ref, valid_from=vf, valid_to=vt, km=km,
                                        source="Khách hàng khai khi đặt lịch (bay khu vực)")

    def _centerline_km(self, p: geo.Pt) -> float:
        mon = getattr(self, "monitor", None)
        if mon is None:
            return 0.0
        return mon.centerline.project(p)[1] / 1000.0

    def occupancy(self, start: dt.datetime, end: dt.datetime) -> list[dict]:
        """Công khai: vùng bay khu vực đã xếp lịch trong khoảng giờ (không lộ khách hàng), để khách chọn vùng, giờ trống."""
        flights = self.scheduling.ops.flights_between(start, end, ("scheduled", "cleared", "suspended", "airborne"))
        out = []
        for f in flights:
            for bid in f["block_ids"]:
                if not is_area_block(bid):
                    continue
                a = self.by_block(bid)
                if a is None:
                    continue
                out.append({"queue_no": f["queue_no"], "block_id": bid, "name": a.name, "state": f["state"],
                            "starts_at": f["starts_at"], "ends_at": f["ends_at"],
                            "geometry": a.geometry, "floor_m": a.floor_m, "ceiling_m": a.ceiling_m, "ref": a.floor_ref})
        return out
