"""Mục 8.4, AT-09 (phần B1): chính sách cắt giảm theo mức, trạm báo đã áp; L2 khoá xếp lịch chặng và cảnh báo chuyến đang bay;
L4 cảnh báo khi lưu điện ít hơn thời gian bay còn lại."""
from __future__ import annotations

import time

import pytest

from b1.identity.roles import Role
from tests.test_scheduling import get, run, submit
from tests.test_stop_ladder import tel
from tests.test_surveillance import now, post, station, status


@pytest.fixture
def restore(app, client, make_user):
    used = []

    def _use(sid):
        used.append(sid)
        return station(make_user, sid)
    yield _use
    for sid in used:  # trả trạm về L0 cho các bài sau (app dùng chung cả phiên)
        post(client, station(make_user, sid), sid, [status(now())])
    app.state.monitor.tick()


def deg(client, h):
    r = client.get("/v1/surveillance/degradation", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_policy_order_and_compliance(client, app, make_user, restore, monkeypatch):
    _, aud = make_user(Role.AUDITOR)
    h = restore("RIS-2")
    post(client, h, "RIS-2", [status(now(), backhaul="cellular")])
    pol = client.get("/ris/v1/stations/RIS-2/policy", headers=h).json()
    assert pol["level"] == "L1" and pol["video"] == {"mode": "1080p", "maxKbps": 2000.0} and pol["spectrum"] is True
    assert pol["safety"] == {"minKbps": 150.0, "cut": False} and pol["order"] == ["video", "auxiliary", "safety"]
    assert client.get("/ris/v1/stations/RIS-3/policy", headers=h).status_code == 403
    # Chưa áp quá hạn → cảnh báo; áp xong → hết cảnh báo
    monkeypatch.setattr(app.state.settings, "degradation_policy_grace_s", 0.0)
    app.state.degradation._last_tick = 0.0
    app.state.degradation.tick()
    time.sleep(0.01)
    app.state.degradation._last_tick = 0.0
    app.state.degradation.tick()
    assert app.state.monitor.is_open(None, "STATION_POLICY", "RIS-2")
    st = {x["station_id"]: x for x in deg(client, aud)["stations"]}["RIS-2"]
    assert st["level"] == "L1" and st["policy_applied"] is False
    post(client, h, "RIS-2", [{**status(now(), backhaul="cellular"), "policyVersion": pol["version"], "videoMode": "1080p",
                               "videoKbps": 1950, "safetyKbps": 42.0}])
    app.state.degradation._last_tick = 0.0
    app.state.degradation.tick()
    assert not app.state.monitor.is_open(None, "STATION_POLICY", "RIS-2")
    st = {x["station_id"]: x for x in deg(client, aud)["stations"]}["RIS-2"]
    assert st["policy_applied"] is True and st["video_mode"] == "1080p" and st["safety_kbps"] == 42.0
    live = client.get("/v1/live", headers=aud).json()
    assert {s["station_id"]: s for s in live["stations"]}["RIS-2"]["policy_applied"] is True
    # L4: tắt camera và giám sát phổ trước, không cắt dữ liệu an toàn
    post(client, h, "RIS-2", [status(now(), power="ups")])
    pol4 = client.get("/ris/v1/stations/RIS-2/policy", headers=h).json()
    assert pol4["level"] == "L4" and pol4["camera"] is False and pol4["spectrum"] is False and pol4["video"]["mode"] == "off"
    assert pol4["safety"]["cut"] is False and pol4["version"] != pol["version"]


def test_l2_locks_segment_and_warns_airborne(client, app, flying, make_user, restore):
    _, aud = make_user(Role.AUDITOR)
    f = flying()  # khối 1
    tel(client, f, km=3.0)
    h = restore("RIS-2")
    post(client, h, "RIS-2", [status(now())])
    app.state.surveillance.station_seen["RIS-2"] = time.monotonic() - 60  # mất tín hiệu
    d = deg(client, aud)
    assert d["locked_blocks"] == {"block-1": ["RIS-2"], "block-2": ["RIS-2"]} and d["corridor_level"] == "L2"
    assert "RIS-2" in app.state.degradation.segment_lock(["block-2"]) and app.state.degradation.segment_lock(["block-4"]) is None
    app.state.degradation._last_tick = 0.0
    app.state.degradation.tick()
    assert app.state.monitor.is_open(f["fid"], "SEGMENT_DEGRADED", "RIS-2")
    assert client.get("/v1/live", headers=aud).json()["locked_blocks"] == {"block-1": ["RIS-2"], "block-2": ["RIS-2"]}
    post(client, h, "RIS-2", [status(now())])  # trạm hoạt động lại
    app.state.degradation._last_tick = 0.0
    app.state.degradation.tick()
    assert not app.state.monitor.is_open(f["fid"], "SEGMENT_DEGRADED", "RIS-2") and deg(client, aud)["locked_blocks"] == {}


def test_l4_ups_shorter_than_remaining_flight(client, app, flying, make_user, restore):
    f = flying(minutes=120)
    tel(client, f, km=3.0)
    h = restore("RIS-1")
    post(client, h, "RIS-1", [{**status(now(), power="ups"), "upsMinutesLeft": 30}])
    app.state.degradation._last_tick = 0.0
    app.state.degradation.tick()
    assert app.state.monitor.is_open(f["fid"], "SEGMENT_DEGRADED", "RIS-1:ups")
    post(client, h, "RIS-1", [{**status(now(), power="ups"), "upsMinutesLeft": 600}])
    app.state.degradation._last_tick = 0.0
    app.state.degradation.tick()
    assert not app.state.monitor.is_open(f["fid"], "SEGMENT_DEGRADED", "RIS-1:ups")


def test_scheduling_holds_items_through_down_station(client, app, onboard, make_user, restore):
    from tests.test_scheduling import clean  # noqa: F401  (dọn bảng xếp lịch như test_scheduling)
    o = onboard()
    h = restore("RIS-5")
    post(client, h, "RIS-5", [status(now())])
    app.state.surveillance.station_seen["RIS-5"] = time.monotonic() - 60
    client.put("/v1/scheduling/params/open_blocks", json={"value": ["block-1", "block-2", "block-3", "block-4"]}, headers=o["staff"])
    a = submit(client, o, days=(12,), blocks=("block-4",)).json()
    b = submit(client, onboard(), days=(12,), slot=1, blocks=("block-1",)).json()
    res = run(client, o)
    ia = get(client, o, a["id"])["items"][0]
    assert ia["status"] == "requested" and ia["last_reason"] == "STATION_DOWN"
    assert any(d["decision"] == "held" and "RIS-5" in d["detail"] for d in res["decisions"])
    assert any(d["decision"] == "scheduled" and d["queue_no"] == b["queue_no"] for d in res["decisions"])
    post(client, h, "RIS-5", [status(now())])  # trạm lại hoạt động: kỳ sau xếp được
    run(client, o)
    assert get(client, o, a["id"])["items"][0]["status"] == "scheduled"
