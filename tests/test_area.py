"""Bay khu vực ngoài hành lang (b1.area): khai phạm vi và thời gian khi đặt lịch, thừa kế xếp lịch, vùng trời, giám sát, USS."""
from __future__ import annotations

import datetime as dt
import uuid

import pytest
import sqlalchemy as sa

from b1 import geo
from b1.airspace import package as pkg
from b1.audit.service import SYSTEM
from b1.monitoring import rules
from b1.scheduling.calendar import TZ

# Cánh đồng phía đông hành lang, cách Khối 1 khoảng 10 km (ngoài hành lang).
EAST = (106.56, 11.20)


@pytest.fixture(autouse=True)
def clean(app):
    with app.state.engine.begin() as c:
        c.execute(sa.text("TRUNCATE scheduling.request_item, scheduling.flight_request, scheduling.block_reason, "
                          "scheduling.scheduling_run, scheduling.param, scheduling.queue_counter, operations.flight, "
                          "area.operating_area, control.mission"))


WIDE = {"type": "Polygon", "coordinates": [[[106.0, 10.9], [106.8, 10.9], [106.8, 11.8], [106.0, 11.8], [106.0, 10.9]]]}


@pytest.fixture
def onboard(onboard, client):
    """Như hồ sơ đầy đủ chung, cộng phạm vi ghi trên giấy phép thử nghiệm (bay khu vực phải nằm trong phạm vi giấy phép)."""
    def _make(*a, scope: dict | None = None, **kw):
        o = onboard(*a, **kw)
        sc = {"area": WIDE, "ceiling_m": 150} if scope is None else scope
        if sc and "test_permit" in o["docs"]:
            r = client.post(f"/v1/registry/documents/{o['docs']['test_permit']}/verify", headers=o["staff"],
                            json={"decision": "verified", "scope": sc})
            assert r.status_code == 200, r.text
        return o
    return _make


def square(center=EAST, half_m=500.0) -> dict:
    kx, ky = geo.scale(center[1])
    dx, dy = half_m / kx, half_m / ky
    lon, lat = center
    return {"type": "Polygon", "coordinates": [[[lon - dx, lat - dy], [lon + dx, lat - dy], [lon + dx, lat + dy],
                                                [lon - dx, lat + dy], [lon - dx, lat - dy]]]}


def window(days=10, start="08:00", end="10:00") -> dict:
    d = dt.datetime.now(TZ).date() + dt.timedelta(days=days)
    sh, sm = map(int, start.split(":"))
    eh, em = map(int, end.split(":"))
    return {"starts_at": dt.datetime(d.year, d.month, d.day, sh, sm, tzinfo=TZ).isoformat(),
            "ends_at": dt.datetime(d.year, d.month, d.day, eh, em, tzinfo=TZ).isoformat()}


def body(o=None, geometry=None, circle=None, floor=0, ceiling=120, windows=None, group=3, name="Cánh đồng thử") -> dict:
    b = {"name": name, "floor_m": floor, "ceiling_m": ceiling, "windows": windows or [window()]}
    if circle:
        b["circle"] = circle
    else:
        b["geometry"] = geometry or square()
    if o:
        b.update(aircraft_id=o["aircraft_id"], pilot_id=o["pilot_id"], priority_group=group, priority_basis="Công văn 12" if group < 3 else None)
    return b


def submit(client, o, **kw):
    return client.post("/v1/area/requests", json=body(o, **kw), headers=o["customer"])


def confirm_group(client, o, rid, group):
    assert client.post(f"/v1/scheduling/requests/{rid}/priority", json={"group": group}, headers=o["staff"]).status_code == 200


def run(client, o):
    r = client.post("/v1/scheduling/runs", headers=o["staff"])
    assert r.status_code == 201, r.text
    return r.json()


def get(client, o, rid):
    return client.get(f"/v1/scheduling/requests/{rid}", headers=o["customer"]).json()


# ---------- hình học ----------

def test_geometry_helpers():
    sq = square(half_m=500)["coordinates"][0]
    assert geo.ring_area_m2(sq) == pytest.approx(1e6, rel=1e-3)
    assert geo.ring_span_m(sq) == pytest.approx(1414.2, rel=1e-3)
    assert not geo.ring_self_intersects(sq)
    assert geo.ring_self_intersects([(0, 0), (1, 1), (1, 0), (0, 1)])
    far = square((EAST[0] + 0.02, EAST[1]), 500)["coordinates"][0]
    assert not geo.rings_intersect(sq, far) and geo.ring_distance_m(sq, far) == pytest.approx(2 * 0.01 * geo.scale(EAST[1])[0] - 1000, rel=1e-2)
    inner = square(EAST, 100)["coordinates"][0]
    assert geo.rings_intersect(sq, inner) and geo.ring_distance_m(sq, inner) == 0
    c = geo.circle_ring(EAST, 1000)
    assert all(geo.distance_m(EAST, p) >= 999.9 for p in c)  # đa giác ngoại tiếp: bao trọn đường tròn khai


# ---------- kiểm phạm vi, thời gian ----------

def test_check_ok_with_warnings(client, onboard):
    o = onboard()
    r = client.post("/v1/area/check", json=body(), headers=o["customer"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ok"] and j["problems"] == [] and j["area_km2"] == pytest.approx(1.0, rel=1e-2)
    assert any("area_bounds" in w for w in j["warnings"])
    assert any("10 km" in w for w in j["warnings"])  # dải biên giới chưa có dữ liệu: cảnh báo, không chặn
    assert j["busy"] == []


@pytest.mark.parametrize("kw,msg", [
    ({"geometry": {"type": "Polygon", "coordinates": [[[106.5, 11.2], [106.51, 11.21], [106.51, 11.2], [106.5, 11.21], [106.5, 11.2]]]}},
     "tự cắt"),
    ({"geometry": square(half_m=3000)}, "diện tích"),
    ({"ceiling": 300}, "trần tối đa"),
    ({"floor": 100, "ceiling": 105}, "cao hơn sàn"),
    ({"windows": [window(start="17:00", end="19:00")]}, "giờ khai thác"),
    ({"windows": [window(start="06:00", end="11:00")]}, "tối đa 4 giờ"),
    ({"windows": [window(days=0)]}, "từ ngày mai"),
    ({"windows": [window(start="08:00", end="10:00"), window(start="09:00", end="11:00")]}, "chồng lên nhau"),
    ({"geometry": square((106.20, 11.60), 800)}, "rào địa lý cứng"),   # phía bắc ranh Khối 4
    ({"circle": {"center": [106.5, 11.2], "radius_m": 10}}, "bán kính tối thiểu"),
])
def test_invalid_area_rejected_and_logged(client, app, onboard, kw, msg):
    o = onboard()
    r = submit(client, o, **kw)
    assert r.status_code == 422 and msg in r.json()["detail"], r.text
    assert app.state.audit.list(action="area.request.submit", target_id=o["customer_id"])[-1].outcome == "rejected"


def test_area_touching_corridor_warns(client, onboard):
    o = onboard()
    j = client.post("/v1/area/check", json=body(geometry=square((106.40, 11.18), 400)), headers=o["customer"]).json()
    assert j["ok"] and any(t["id"] == "block-1" for t in j["touches"])
    assert any("ceiling-approach" == t["id"] for t in j["touches"])  # trần vùng tiếp cận Tân Sơn Nhất chạm vùng: đã kiểm


# ---------- nộp, xếp lịch, vùng trời ----------

def test_submit_gets_kv_number_and_is_scheduled_into_area_block(client, app, onboard):
    o = onboard()
    r = submit(client, o, circle={"center": list(EAST), "radius_m": 600}, windows=[window(10), window(11, "13:00", "15:30")])
    assert r.status_code == 201, r.text
    j = r.json()
    local = dt.datetime.fromisoformat(j["queue_at"]).astimezone(TZ)
    assert j["kind"] == "area" and j["status"] == "queued" and j["queue_no"] == f"KV-{local:%Y%m%d}-0001"
    kv = j["block_ids"][0]
    assert kv.startswith("KV-") and j["area"]["block_id"] == kv and j["area"]["declared"]["circle"]["radius_m"] == 600
    assert [i["slot"] for i in j["items"]] == [-1, -1]
    res = run(client, o)
    assert res["summary"].get("scheduled") == 2, res
    j = get(client, o, j["id"])
    assert j["status"] == "scheduled"
    f = client.get(f"/v1/flights/{j['items'][1]['flight_id']}", headers=o["staff"]).json()
    assert f["block_ids"] == [kv] and f["request_ref"] == j["queue_no"]
    assert dt.datetime.fromisoformat(f["starts_at"]).astimezone(TZ).strftime("%H:%M") == "13:00"
    b = app.state.airspace.area_block(kv)
    assert b["kind"] == "area" and b["ceiling_m"] == 120 and b["valid_to"] > b["valid_from"]
    # kế hoạch kích hoạt, gói hiệp đồng dùng lại nguyên luồng của khối hành lang
    acts, skipped = app.state.airspace.plan_from_flights(SYSTEM, [app.state.operations.flights_between(
        dt.datetime.fromisoformat(f["starts_at"]), dt.datetime.fromisoformat(f["ends_at"]))[0]])
    assert len(acts) == 1 and not skipped and acts[0].block_id == kv
    content = app.state.airspace.package(acts[0].id)
    assert content["block"]["kind"] == "area"
    assert "Vùng bay khu vực ngoài hành lang" in pkg.as_text(content)


def test_overlapping_areas_priority_decides(client, onboard):
    a, b = onboard(tier="C"), onboard(tier="C")
    ra = submit(client, a, ceiling=120).json()
    rb = submit(client, b, ceiling=120, group=2, geometry=square((EAST[0] + 0.003, EAST[1]), 500)).json()  # chồng lên vùng a
    confirm_group(client, b, rb["id"], 2)
    run(client, a)
    ia, ib = get(client, a, ra["id"])["items"][0], get(client, b, rb["id"])["items"][0]
    assert ib["status"] == "scheduled"                                       # nhóm 2 thắng nhóm 3
    assert ia["status"] == "not_scheduled" and ia["last_reason"] == "AIRSPACE_TAKEN"


def test_vertical_and_horizontal_separation_allow_both(client, onboard):
    a, b, c = onboard(), onboard(), onboard()
    ra = submit(client, a, floor=0, ceiling=60).json()
    rb = submit(client, b, floor=90, ceiling=140).json()                     # cách tầng 30 m
    far = square((EAST[0] + 0.02, EAST[1]), 500)                             # cách ngang ~1,2 km
    rc = submit(client, c, geometry=far).json()
    run(client, a)
    st = [get(client, o, r["id"])["items"][0]["status"] for o, r in ((a, ra), (b, rb), (c, rc))]
    assert st == ["scheduled", "scheduled", "not_scheduled"]                 # vùng c trùng giờ: vượt 2 chuyến khu vực đồng thời
    assert get(client, c, rc["id"])["items"][0]["last_reason"] == "AREA_FULL"


def test_area_and_corridor_flight_cannot_share_airspace(client, onboard):
    corr, area = onboard(tier="A"), onboard(tier="C")
    d = dt.datetime.now(TZ).date() + dt.timedelta(days=12)
    rc = client.post("/v1/scheduling/requests", headers=corr["customer"], json={
        "aircraft_id": corr["aircraft_id"], "pilot_id": corr["pilot_id"], "block_ids": ["block-1"],
        "items": [{"day": str(d), "slot": 1}]}).json()                        # khung 2: 08:30–10:30
    ra = submit(client, area, geometry=square((106.40, 11.18), 400), windows=[window(12, "09:00", "10:00")]).json()
    rfar = submit(client, onboard(), windows=[window(12, "09:00", "10:00")]).json()
    run(client, corr)
    assert get(client, corr, rc["id"])["items"][0]["status"] == "scheduled"   # hạng A xét trước
    ia = get(client, area, ra["id"])["items"][0]
    assert ia["status"] == "not_scheduled" and ia["last_reason"] == "AIRSPACE_TAKEN"
    assert rfar["status"] == "queued"


def test_corridor_flight_yields_to_higher_priority_area(client, onboard):
    corr, area = onboard(tier="C"), onboard(tier="C")
    d = dt.datetime.now(TZ).date() + dt.timedelta(days=13)
    rc = client.post("/v1/scheduling/requests", headers=corr["customer"], json={
        "aircraft_id": corr["aircraft_id"], "pilot_id": corr["pilot_id"], "block_ids": ["block-1"],
        "items": [{"day": str(d), "slot": 1}]}).json()
    ra = submit(client, area, group=1, geometry=square((106.40, 11.18), 400), windows=[window(13, "09:00", "10:00")]).json()
    confirm_group(client, area, ra["id"], 1)
    run(client, corr)
    assert get(client, area, ra["id"])["items"][0]["status"] == "scheduled"
    ic = get(client, corr, rc["id"])["items"][0]
    assert ic["status"] == "not_scheduled" and ic["last_reason"] == "AREA_TAKEN"


def test_incomplete_profile_gets_provisional_number(client, onboard):
    o = onboard(skip={"pilot_licence"})
    j = submit(client, o).json()
    assert j["status"] == "provisional" and j["queue_no"].startswith("TAM-") and j["missing"]


# ---------- giám sát, USS, thời tiết, nhiệm vụ ----------

def _scheduled_area(client, app, o, **kw) -> tuple[str, dict]:
    j = submit(client, o, **kw).json()
    run(client, o)
    item = get(client, o, j["id"])["items"][0]
    return j["block_ids"][0], app.state.operations.flight(uuid.UUID(item["flight_id"]))


def test_monitoring_uses_area_not_centerline(client, app, onboard):
    o = onboard()
    kv, flight = _scheduled_area(client, app, o)
    sp = app.state.airspace
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    a = sp.create_activation(SYSTEM, kv, now - dt.timedelta(minutes=30), now + dt.timedelta(hours=2), [])
    sp.coordinate(SYSTEM, a.id, result="approved", package_sha256=pkg.sha256(sp.package(a.id)), reference="CV-KV/1",
                  counterpart="Kiểm thử")
    sp.activate(SYSTEM, a.id)
    app.state.monitor.invalidate_context()
    ctx = app.state.monitor.context([kv])
    assert ctx.area and ctx.keep_in and ctx.keep_in[0]["block_id"] == kv
    feat = next(f for f in sp.geofence()["features"] if f["properties"].get("block_id") == kv)
    assert feat["properties"]["block_kind"] == "area"
    th = rules.Thresholds()
    row = {"lon": EAST[0], "lat": EAST[1], "alt_agl": 80, "alt_amsl": 105, "c2_state": "ok", "battery_pct": 80}
    conds, m = rules.evaluate(row, ctx, th)
    assert m["lateral_m"] > 5000 and conds == []                             # xa tim tuyến nhưng trong vùng: không cảnh báo
    conds, _ = rules.evaluate({**row, "alt_agl": 130}, ctx, th)
    assert [c.kind for c in conds] == ["CEILING"]
    conds, _ = rules.evaluate({**row, "lon": EAST[0] + 0.01}, ctx, th)
    assert [c.kind for c in conds] == ["BOUNDARY"] and conds[0].data["conformance"] == "nonconforming"
    conds, _ = rules.evaluate({**row, "lon": EAST[0] + 0.0040}, ctx, th)     # còn ~64 m tới ranh
    assert [c.kind for c in conds] == ["GEOFENCE_NEAR"]


def test_uss_volume_is_declared_area_without_inset(client, app, onboard):
    o = onboard()
    kv, flight = _scheduled_area(client, app, o, floor=10, ceiling=90)
    vols = app.state.uss.volumes(flight)
    assert len(vols) == 1
    v = vols[0]["volume"]
    pts = [(x["lng"], x["lat"]) for x in v["outline_polygon"]["vertices"]]
    assert geo.ring_area_m2(pts) == pytest.approx(1e6, rel=1e-2)
    assert v["altitude_lower"]["value"] == pytest.approx(app.state.uss.to_w84(10, "AGL"))
    assert v["altitude_upper"]["value"] == pytest.approx(app.state.uss.to_w84(90, "AGL"))


def test_weather_for_area_uses_nearby_stations(client, app, onboard):
    o = onboard()
    kv, flight = _scheduled_area(client, app, o)
    w = app.state.weather.assess([kv], flight["starts_at"], flight["ends_at"])
    seg = w["segments"][0]
    assert seg["block_id"] == kv and seg["km"] is None and seg["stations"]


def test_mission_on_corridor_block_cancels_touching_area_flight(client, app, onboard):
    from b1.audit.service import Actor
    o = onboard()
    kv, flight = _scheduled_area(client, app, o, geometry=square((106.40, 11.18), 400), windows=[window(9, "09:00", "10:00")])
    far_kv, far_flight = _scheduled_area(client, app, onboard(), windows=[window(9, "09:00", "10:00")])
    ctl = app.state.control
    out = ctl.activate_mission(Actor(uuid.uuid4(), "trưởng bộ phận"), request_reference="CV-NV/1", requesting_agency="Kiểm thử", block_ids=["block-1"],
                               starts_at=flight["starts_at"] - dt.timedelta(hours=1), ends_at=flight["ends_at"] + dt.timedelta(hours=1))
    ids = {c["flight_id"] for c in out["cancelled_flights"]}
    assert str(flight["id"]) in ids and str(far_flight["id"]) not in ids
    with app.state.engine.begin() as c:
        c.execute(sa.text("UPDATE control.mission SET state = 'ended'"))


def test_occupancy_is_public_without_customer(client, app, onboard):
    o = onboard()
    kv, flight = _scheduled_area(client, app, o)
    other = onboard()
    r = client.get("/v1/area/occupancy", params={"start": (flight["starts_at"] - dt.timedelta(hours=1)).isoformat(),
                                                 "end": (flight["ends_at"] + dt.timedelta(hours=1)).isoformat()},
                   headers=other["customer"])
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert [i["block_id"] for i in items] == [kv] and "customer_id" not in items[0]
    chk = client.post("/v1/area/check", json=body(windows=[window(10)]), headers=other["customer"]).json()
    assert [b["block_id"] for b in chk["busy"]] == [kv]


# ---------- đồng bộ với giấy phép bay, điều chỉnh ----------

def _set_scope(client, o, scope):
    r = client.post(f"/v1/registry/documents/{o['docs']['test_permit']}/verify", headers=o["staff"],
                    json={"decision": "verified", "scope": scope})
    assert r.status_code == 200, r.text


def test_permit_without_scope_gives_provisional_until_scope_recorded(client, onboard):
    o = onboard(scope={})
    j = submit(client, o).json()
    assert j["status"] == "provisional" and [m["rule"] for m in j["missing"]] == ["PERMIT_SCOPE"]
    _set_scope(client, o, {"area": WIDE, "ceiling_m": 150})
    r = client.post(f"/v1/scheduling/requests/{j['id']}/recheck", headers=o["customer"]).json()
    assert r["status"] == "queued" and r["queue_no"].startswith("KV-")


@pytest.mark.parametrize("scope,msg", [
    ({"area": square((106.70, 11.50), 500), "ceiling_m": 150}, "vùng ra ngoài vùng được phép"),
    ({"area": WIDE, "ceiling_m": 100}, "trần 120 m > 100 m"),
    ({"area": WIDE, "ceiling_m": 150, "hours": ["09:00", "17:00"]}, "giờ bay ngoài 09:00–17:00"),
])
def test_request_beyond_permit_scope_rejected(client, onboard, scope, msg):
    o = onboard(scope=scope)
    r = submit(client, o)
    assert r.status_code == 422 and "vượt phạm vi giấy phép" in r.json()["detail"] and msg in r.json()["detail"], r.text


def test_scope_only_on_permits(client, onboard):
    o = onboard()
    r = client.post(f"/v1/registry/documents/{o['docs']['insurance']}/verify", headers=o["staff"],
                    json={"decision": "verified", "scope": {"area": WIDE, "ceiling_m": 150}})
    assert r.status_code == 422
    bad = client.post(f"/v1/registry/documents/{o['docs']['test_permit']}/verify", headers=o["staff"],
                      json={"decision": "verified", "scope": {"area": WIDE, "ceiling_m": 100, "floor_m": 120}})
    assert bad.status_code == 422


def test_run_blocks_when_permit_scope_shrinks(client, onboard):
    o = onboard()
    j = submit(client, o).json()
    assert j["status"] == "queued"
    _set_scope(client, o, {"area": WIDE, "ceiling_m": 80})                    # cán bộ sửa theo giấy phép mới
    res = run(client, o)
    assert any(d["decision"] == "blocked" and "PERMIT_SCOPE" in d["reason"] for d in res["decisions"]), res
    assert get(client, o, j["id"])["items"][0]["status"] == "requested"


def test_amend_area_time_and_ceiling_before_scheduling(client, app, onboard):
    o = onboard()
    j = submit(client, o).json()
    new = body(geometry=square(EAST, 300), floor=10, ceiling=100, windows=[window(15, "14:00", "16:00")], name="Vùng mới")
    r = client.put(f"/v1/area/requests/{j['id']}", json=new, headers=o["customer"])
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["queue_no"] == j["queue_no"] and k["queue_at"] == j["queue_at"]  # giữ số và thời điểm đến
    assert k["area"]["ceiling_m"] == 100 and k["area"]["name"] == "Vùng mới" and k["area"]["area_km2"] == pytest.approx(0.36, rel=1e-2)
    assert sorted((i["status"], i["last_reason"]) for i in k["items"]) == [("cancelled", "AMENDED"), ("requested", None)]
    run(client, o)
    k = get(client, o, j["id"])
    item = next(i for i in k["items"] if i["status"] == "scheduled")
    assert dt.datetime.fromisoformat(item["starts_at"]).astimezone(TZ).strftime("%H:%M") == "14:00"
    assert app.state.airspace.area_block(k["block_ids"][0])["ceiling_m"] == 100
    # đã xếp: không điều chỉnh được nữa
    assert client.put(f"/v1/area/requests/{j['id']}", json=new, headers=o["customer"]).status_code == 409
    other = onboard()
    assert client.put(f"/v1/area/requests/{j['id']}", json=new, headers=other["customer"]).status_code in (403, 404)


def test_amend_beyond_permit_rejected(client, onboard):
    o = onboard(scope={"area": WIDE, "ceiling_m": 120})
    j = submit(client, o).json()
    r = client.put(f"/v1/area/requests/{j['id']}", json=body(ceiling=140), headers=o["customer"])
    assert r.status_code == 422 and "vượt phạm vi giấy phép" in r.json()["detail"]


def test_check_with_aircraft_reports_permit_scope(client, onboard):
    o = onboard(scope={"area": WIDE, "ceiling_m": 100})
    j = client.post("/v1/area/check", json={**body(), "aircraft_id": o["aircraft_id"]}, headers=o["customer"]).json()
    assert not j["ok"] and any("vượt phạm vi giấy phép" in x for x in j["problems"])
    other = onboard()
    r = client.post("/v1/area/check", json={**body(), "aircraft_id": o["aircraft_id"]}, headers=other["customer"])
    assert r.status_code in (403, 404)


def test_satellite_map_config_and_csp(client):
    cfg = client.get("/portal/config.json").json()["map"]
    assert cfg["satellite"].startswith("https://") and "{z}" in cfg["satellite"] and cfg["attribution"]
    csp = client.get("/portal/").headers["content-security-policy"]
    assert "img-src 'self' data: blob: https://server.arcgisonline.com;" in csp and "script-src 'self';" in csp
    assert client.get("/ops/area").status_code == 200
    assert client.get("/portal/static/vendor/leaflet/leaflet-src.esm.js").status_code == 200
