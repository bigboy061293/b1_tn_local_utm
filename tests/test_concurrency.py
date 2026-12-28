"""Nhiều yêu cầu cùng lúc không làm cạn kết nối CSDL (gop-y #81)."""
from __future__ import annotations

import asyncio
import time

import httpx
import pytest

from b1.gate import DbGate
from tests.test_schedule_safety import day, second_aircraft, submit


def together(app, calls):
    """Gửi mọi yêu cầu cùng lúc trên một vòng lặp, như uvicorn. Trả [(mã, giây)]."""
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://b1", timeout=60) as c:
            async def one(method, url, kw):
                t = time.monotonic()
                r = await c.request(method, url, **kw)
                return r.status_code, time.monotonic() - t
            return await asyncio.gather(*(one(*x) for x in calls))
    return asyncio.run(go())


def test_many_dossier_checks_at_once_do_not_exhaust_connections(app, client, onboard):
    o = onboard()
    check = ("POST", "/v1/scheduling/check", {"headers": o["customer"], "json": {
        "aircraft_id": o["aircraft_id"], "pilot_id": o["pilot_id"], "bvlos": True, "items": [{"day": day(20), "slot": 0}]}})
    others = [("GET", "/v1/registry/pilots", {"headers": o["customer"]}), ("GET", "/v1/airspace/state", {"headers": o["staff"]})]
    # Route này giữ phiên của mình trong lúc gọi dịch vụ xếp lịch và hồ sơ: kiểu lồng nhau gây ra lỗi.
    rid = submit(client, o)["id"]
    nested = ("GET", f"/v1/scheduling/requests?with_missing=true&customer_id={o['customer_id']}", {"headers": o["staff"]})
    got = together(app, [nested, check] * 25 + [("GET", f"/v1/scheduling/requests/{rid}", {"headers": o["customer"]})] * 10 + others * 5)
    assert {s for s, _ in got} == {200}
    assert max(t for _, t in got) < 20  # hết giờ chờ kết nối là 30 giây
    assert app.state.engine.pool.checkedout() == 0


def test_one_call_checks_every_aircraft(client, onboard):
    o = onboard()
    ready = client.post("/v1/registry/aircraft", headers=o["customer"], json={
        "uas_id": "1581F" + o["aircraft_id"].replace("-", "")[:14].upper(), "mtow_kg": 5, "max_speed_ms": 15, "config_ref": "x"}).json()["id"]
    ask = lambda **kw: client.post("/v1/scheduling/check-aircraft", headers=o["customer"],  # noqa: E731
                                   json={"pilot_id": o["pilot_id"], "bvlos": True, "item": {"day": day(20), "slot": 0}, **kw})
    r = ask()
    assert r.status_code == 200, r.text
    got = {x["aircraft_id"]: x["eligible"] for x in r.json()["items"]}
    assert got == {o["aircraft_id"]: True, ready: False}
    second = second_aircraft(client, o)
    assert {x["aircraft_id"]: x["eligible"] for x in ask().json()["items"]}[second] is True
    assert ask(item={"day": day(20), "slot": 9}).status_code == 422
    assert client.post("/v1/scheduling/check-aircraft", headers=o["staff"], json={
        "pilot_id": o["pilot_id"], "item": {"day": day(20), "slot": 0}}).status_code in (403, 404)


@pytest.mark.parametrize("path,query,lane", [
    ("/v1/scheduling/check", b"", "office"), ("/v1/registry/pilots", b"", "office"), ("/v1/i07/telemetry", b"", "live"), ("/v1/stops", b"", "live"),
    ("/healthz", b"", None), ("/portal/static/app.js", b"", None), ("/v1/monitoring/stream", b"", None),
    ("/v1/i07/flights/x/commands", b"after=1&wait=25", None), ("/v1/i07/flights/x/commands", b"after=1&wait=0", "live")])
def test_gate_lanes(path, query, lane):
    assert DbGate.lane({"method": "GET", "path": path, "query_string": query}) == lane


def test_full_office_lane_does_not_delay_live_requests():
    running = {"office": 0, "live": 0}
    peak = dict(running)

    async def inner(scope, receive, send):
        k = "office" if scope["path"].startswith("/v1/registry") else "live"
        running[k] += 1
        peak[k] = max(peak[k], running[k])
        await asyncio.sleep(0.2)
        running[k] -= 1

    async def go():
        gate = DbGate(inner, office=2, live=2)
        call = lambda p: gate({"type": "http", "method": "GET", "path": p, "query_string": b""}, None, None)  # noqa: E731
        office = [asyncio.create_task(call("/v1/registry/pilots")) for _ in range(10)]
        await asyncio.sleep(0)
        t = time.monotonic()
        await call("/v1/stops")
        live = time.monotonic() - t
        await asyncio.gather(*office)
        return live
    assert asyncio.run(go()) < 0.4 and peak == {"office": 2, "live": 1}
