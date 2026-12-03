"""Rủi ro thời tiết (Mục 4.5, F-02, F-04): được bay, thận trọng, không bay theo đoạn tuyến, lớp độ cao, giới hạn phương tiện."""
from __future__ import annotations

import contextlib
import datetime as dt

import pytest
from sqlalchemy import delete

from b1.identity.roles import Role
from b1.monitoring import weather as wx
from tests.test_takeoff_clearance import BODY, clear, failed_codes

NOW = dt.datetime(2026, 12, 3, 5, 0, tzinfo=dt.timezone.utc)
GOOD = {"windSpeedMs": 4, "windGustMs": 6, "rainMmH": 0, "temperatureC": 30, "visibilityM": 10000, "cloudBaseM": 1200,
        "lightningKm": 50, "heightAglM": 10}


def rec(kind="measured", age_s=60, station="RIS-1", **kw):
    return {"station_id": station, "kind": kind, "t": NOW - dt.timedelta(seconds=age_s), "data": {**GOOD, **kw, "kind": kind}}


def test_rules():
    lim, defaulted = wx.effective_limits({"maxWindMs": 12, "khong-co": 1, "maxGustMs": "x"})
    assert lim["maxWindMs"] == 12 and "maxWindMs" not in defaulted and "maxGustMs" in defaulted
    assert wx.assess_records([rec()], lim, NOW)[0] == "go"
    d, ps = wx.assess_records([rec(windSpeedMs=13)], lim, NOW)
    assert d == "no_go" and next(p for p in ps if p["param"] == "windSpeedMs")["why"] == "vượt giới hạn"
    assert wx.assess_records([rec(windSpeedMs=10.5)], lim, NOW)[0] == "caution"  # trên 80% giới hạn 12
    assert wx.assess_records([rec(visibilityM=1400)], lim, NOW)[0] == "no_go"   # dưới 1500 m
    assert wx.assess_records([rec(lightningKm=11)], lim, NOW)[0] == "caution"   # dưới 1,2 × 10 km
    assert wx.assess_records([rec(kind="forecast")], lim, NOW)[0] == "caution"  # trong giới hạn nhưng là dự báo
    assert wx.assess_records([rec(kind="forecast", windGustMs=20)], lim, NOW)[0] == "no_go"
    assert wx.assess_records([rec(age_s=3600)], lim, NOW)[0] == "caution"       # số đo cũ
    d, ps = wx.assess_records([], lim, NOW)
    assert d == "caution" and all(p["why"] == "không có số liệu" for p in ps)
    # Nhiều trạm trong đoạn: lấy giá trị bất lợi nhất.
    d, ps = wx.assess_records([rec(), rec(station="RIS-2", windSpeedMs=11)], lim, NOW)
    w = next(p for p in ps if p["param"] == "windSpeedMs")
    assert d == "caution" and w["station_id"] == "RIS-2" and w["value"] == 11


def test_block_station_mapping(app):
    w = app.state.weather
    assert w.stations_for(0, 14.77) == ["RIS-1", "RIS-2"]
    assert w.stations_for(20, 25) == ["RIS-3"]  # không trạm trong đoạn: trạm gần nhất (Km 29,86)


@contextlib.contextmanager
def weather_at(app, station: str, records: list[dict]):
    from b1.surveillance.models import StationRecord
    ids = []
    with app.state.sessionmaker() as s:
        for r in records:
            x = StationRecord(station_id=station, stream="weather", t_source=r.get("t_source"), t_station=r["t"], t_receive=r["t"],
                              data={**GOOD, **r["data"], "stream": "weather"})
            s.add(x)
            s.flush()
            ids.append(x.id)
        s.commit()
    try:
        yield
    finally:
        with app.state.sessionmaker() as s:
            s.execute(delete(StationRecord).where(StationRecord.id.in_(ids)))
            s.commit()


def test_assess_uses_observations_in_window_and_forecast_before(app, client, make_user):
    now = dt.datetime.now(dt.timezone.utc)
    _, h = make_user(Role.CORRIDOR_HEAD)
    obs = [{"t": now - dt.timedelta(minutes=2), "data": {"kind": "measured", "windSpeedMs": 5, "heightAglM": 10}},
           {"t": now - dt.timedelta(minutes=2), "data": {"kind": "measured", "windSpeedMs": 14, "heightAglM": 80}}]
    later = now + dt.timedelta(days=2)
    fc = [{"t": now - dt.timedelta(hours=1), "t_source": later + dt.timedelta(minutes=30),
           "data": {"kind": "forecast", "windGustMs": 22, "heightAglM": 80}}]
    with weather_at(app, "RIS-1", obs + fc):
        # Đang bay: số đo ở lớp gần giữa tầng khối (20–150 m → 85 m) là 14 m/s: không bay.
        r = client.get("/v1/weather/assess", headers=h, params={"block": "block-1", "start": (now - dt.timedelta(minutes=5)).isoformat(),
                                                                "end": (now + dt.timedelta(minutes=30)).isoformat()}).json()
        seg = r["segments"][0]
        assert seg["basis"] == "observed" and "RIS-1" in seg["stations"] and r["decision"] == "no_go"
        w = next(p for p in seg["params"] if p["param"] == "windSpeedMs")
        assert w["value"] == 14 and w["height_agl_m"] == 80 and w["kind_label"] == "số đo"
        assert r["deciding"] and "Gió (m/s) 14.0" in r["deciding"][0] and r["limits_default_keys"]
        # Hai ngày sau: xét dự báo cho khung giờ.
        r = client.get("/v1/weather/assess", headers=h, params={"block": "block-1", "start": later.isoformat(),
                                                                "end": (later + dt.timedelta(hours=1)).isoformat()}).json()
        seg = r["segments"][0]
        g = next(p for p in seg["params"] if p["param"] == "windGustMs")
        assert seg["basis"] == "forecast" and r["decision"] == "no_go" and g["kind"] == "forecast" and g["value"] == 22
    assert client.get("/v1/weather/assess", headers=make_user(Role.CUSTOMER_OPERATOR)[1],
                      params={"block": "block-1", "start": now.isoformat(), "end": later.isoformat()}).status_code == 403


def test_no_go_blocks_takeoff_clearance(app, client, make_user, ready_flight):
    fid = ready_flight(start_in_min=5)
    _, h = make_user(Role.DUTY_SAFETY_OFFICER)
    now = dt.datetime.now(dt.timezone.utc)
    bad = [{"t": now - dt.timedelta(minutes=1), "data": {"kind": "measured", "windGustMs": 25, "heightAglM": 85}}]
    with weather_at(app, "RIS-1", bad):
        r = clear(client, fid, h)
        assert "WEATHER" in failed_codes(r)
        wpre = next(x for x in r.json()["detail"]["failed"] if x["code"] == "WEATHER")
        assert "không bay" in wpre["detail"] and "Gió giật" in wpre["detail"]
        fw = client.get(f"/v1/flights/{fid}/weather", headers=h).json()
        assert fw["decision"] == "no_go" and fw["uas_id"] == "SIM0001B1TN"
    # Hết gió giật (không còn số liệu): thận trọng, không chặn; cán bộ tự kiểm mục thời tiết.
    r = clear(client, fid, h, {**BODY, "weather": {"ok": True, "note": "đã xem gió tại chỗ"}})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("limits,expected", [({"maxGustMs": 30}, "go_or_caution"), (None, "no_go")])
def test_aircraft_limits_override_default(app, limits, expected):
    """Phương tiện khai gió giật tới 30 m/s thì 25 m/s không chặn; không khai thì dùng mặc định 15 m/s."""
    w = app.state.weather
    orig = w.registry.weather_limits_for_uas
    w.registry.weather_limits_for_uas = lambda uas: limits
    now = dt.datetime.now(dt.timezone.utc)
    try:
        with weather_at(app, "RIS-1", [{"t": now - dt.timedelta(minutes=1),
                                        "data": {"kind": "measured", "windGustMs": 25, "heightAglM": 85}}]):
            r = w.assess(["block-1"], now - dt.timedelta(minutes=5), now + dt.timedelta(minutes=30), uas_id="X")
    finally:
        w.registry.weather_limits_for_uas = orig
    assert (r["decision"] != "no_go") if expected == "go_or_caution" else r["decision"] == "no_go"


def test_scheduling_only_warns_on_no_go_forecast():
    """Vu chốt 2026-12-03: dự báo "không bay" khi xếp lịch chỉ cảnh báo, không chặn."""
    import datetime as dt
    import types
    import uuid

    from b1.scheduling.service import SchedulingService

    told = []
    svc = SchedulingService.__new__(SchedulingService)
    svc._tell = lambda r, kind, title, body, dedup=None: told.append((kind, title, body))
    r = types.SimpleNamespace(block_ids=["B01"], uas_id="UAS-1", queue_no="Q-1")
    t0 = dt.datetime(2026, 12, 5, 1, tzinfo=dt.timezone.utc)
    i = types.SimpleNamespace(id=uuid.uuid4(), day=t0.date(), slot=0, starts_at=t0, ends_at=t0 + dt.timedelta(hours=1))
    svc.weather = None
    assert svc._weather_warning(r, i) is None
    svc.weather = types.SimpleNamespace(assess=lambda *a, **k: {"decision": "no_go", "deciding": ["B01: gió 14 m/s"]})
    w = svc._weather_warning(r, i)
    assert w == {"decision": "no_go", "deciding": ["B01: gió 14 m/s"]}
    assert told[0][0] == "weather_warning" and "gió 14 m/s" in told[0][2] and "Lịch vẫn giữ" in told[0][2]
    svc.weather = types.SimpleNamespace(assess=lambda *a, **k: {"decision": "caution", "deciding": []})
    assert svc._weather_warning(r, i) is None
    svc.weather = types.SimpleNamespace(assess=lambda *a, **k: 1 / 0)
    assert svc._weather_warning(r, i) is None
