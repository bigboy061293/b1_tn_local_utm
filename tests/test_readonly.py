"""AT-12: tài khoản chỉ đọc xem được, không sửa được; I-03 API chỉ đọc cho tỉnh và cơ quan quản lý."""
from __future__ import annotations

import datetime as dt
import uuid

import pytest
from fastapi.routing import APIRoute

from b1.identity.roles import Perm, Role
from tests.test_stop_ladder import tel

MUTATING = {"POST", "PUT", "PATCH", "DELETE"}


def required_perms(route: APIRoute) -> set[Perm]:
    """Quyền mà dependency `require(...)` của route đòi (đọc từ closure)."""
    out: set[Perm] = set()
    stack = list(route.dependant.dependencies)
    while stack:
        d = stack.pop()
        fn = d.call
        if fn is not None and getattr(fn, "__closure__", None):
            for name, cell in zip(fn.__code__.co_freevars, fn.__closure__):
                if name == "perms":
                    out |= set(cell.cell_contents)
        stack += d.dependencies
    return out


def api_routes(routes) -> list[APIRoute]:
    """Mọi APIRoute, kể cả trong router được include (FastAPI ≥0.16x gói thành _IncludedRouter)."""
    out = []
    for r in routes:
        if isinstance(r, APIRoute):
            out.append(r)
        elif hasattr(r, "original_router"):
            out += api_routes(r.original_router.routes)
    return out


def mutating_routes(app) -> list[tuple[str, str, APIRoute]]:
    out = []
    for r in api_routes(app.routes):
        for m in sorted(r.methods & MUTATING):
            path = r.path
            for prm in r.dependant.path_params:
                path = path.replace("{" + prm.name + "}", str(uuid.uuid4()) if "id" in prm.name else "block-1")
            out.append((m, path, r))
    return out


@pytest.mark.parametrize("role", [Role.REGULATOR, Role.AUDITOR, Role.LOW_ALTITUDE_COORDINATION])
def test_readonly_roles_cannot_mutate(client, app, make_user, role):
    _, h = make_user(role)
    routes = mutating_routes(app)
    assert len(routes) > 40
    allowed, wrong = [], []
    for m, path, r in routes:
        code = client.request(m, path, headers=h, json={}).status_code
        if code in (401, 403):
            continue
        perms = required_perms(r)
        # Bộ phận điều phối bay tầm thấp quản trị cổng đăng ký bay (Mục 1.1): chỉ các thao tác quản trị cổng, không sửa dữ liệu bay
        if role == Role.LOW_ALTITUDE_COORDINATION and perms and perms <= {Perm.PORTAL_ADMIN}:
            allowed.append(path)
            continue
        wrong.append((m, path, code, sorted(p.value for p in perms)))
    assert not wrong, wrong
    if role != Role.LOW_ALTITUDE_COORDINATION:
        assert not allowed


def test_no_read_only_grant_is_a_write(app):
    """Không quyền ghi nào cấp cho cơ quan quản lý, kiểm toán."""
    from b1.identity.roles import GRANTS
    reads = {Perm.FLIGHT_READ_ALL, Perm.AIRSPACE_READ, Perm.AUDIT_READ, Perm.OVERSIGHT_READ, Perm.PERSONAL_DATA_READ}
    for role in (Role.REGULATOR, Role.AUDITOR):
        held = {p for p, roles in GRANTS.items() if role in roles}
        assert held <= reads, (role, held - reads)


def test_oversight_api_positions_intent_blocks_schedule(client, app, flying, make_user):
    f = flying()
    tel(client, f, km=2.0, t=dt.datetime.now(dt.timezone.utc) - dt.timedelta(milliseconds=300))
    tel(client, f, km=2.05)
    _, reg = make_user(Role.REGULATOR, mfa=False)  # chỉ đọc: không đòi xác thực đa yếu tố
    snap = client.get("/oversight/v1/snapshot", headers=reg)
    assert snap.status_code == 200, snap.text
    s = snap.json()
    me = next(x for x in s["flights"] if x["flight_id"] == str(f["fid"]))
    assert me["state"] == "airborne" and me["position"]["altitude"]["reference"] in ("AMSL", "AGL")
    assert me["velocity"]["ground_speed"] is not None and me["position"]["age_s"] >= 0
    assert me["intent"]["volumes"][0]["block_id"] == "block-1" and me["intent"]["volumes"][0]["ceiling"]["reference"]
    assert [p["t_plus_s"] for p in me["intent"]["projection"]] == [10, 30, 60]
    assert any(b["id"] == "block-1" and b["status"] == "active" for b in s["blocks"])
    assert "operator" not in str(me).lower()
    gj = client.get("/oversight/v1/snapshot.geojson", headers=reg).json()
    kinds = {x["properties"]["kind"] for x in gj["features"]}
    assert {"block", "flight", "projection"} <= kinds
    fl = client.get("/oversight/v1/flights", headers=reg, params={"from": (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)).isoformat()})
    assert fl.status_code == 200 and any(x["flight_id"] == str(f["fid"]) for x in fl.json()["items"])
    assert client.get("/oversight/v1/flights", headers=reg, params={"from": "2026-01-01T00:00:00Z", "to": "2026-03-01T00:00:00Z"}).status_code == 400
    assert client.get("/oversight/v1/blocks", headers=reg).status_code == 200
    # Tài khoản máy của cổng tỉnh đọc được; khách hàng không
    _, prov = make_user(Role.PROVINCE_PORTAL)
    assert client.get("/oversight/v1/snapshot", headers=prov).status_code == 200
    assert client.get("/oversight/v1/snapshot", headers=f["tel"]).status_code == 403
