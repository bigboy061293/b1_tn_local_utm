"""Phần mềm tại trạm (Mục 8.2, 8.4): lưu và chuyển tiếp, gửi bù khi trung tâm hỏng (L3), áp chính sách cắt giảm, màn hình tối thiểu."""
from __future__ import annotations

import datetime as dt
import json
import time
import urllib.request
import uuid

import httpx

from edge.agent import EdgeUI, StationAgent, local_policy
from tests.test_surveillance import adsb, now, post, station, status


def wait(cond, timeout=10.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_local_policy_order():
    assert local_policy("fiber", "grid")["video"]["mode"] == "4k"
    assert local_policy("cellular", "grid")["video"] == {"mode": "1080p", "maxKbps": 2000.0}
    l4 = local_policy("cellular", "ups")
    assert l4["camera"] is False and l4["spectrum"] is False and l4["video"]["mode"] == "off"


def test_store_and_forward_backfill_and_minimal_screen(client, app, make_user, tmp_path):
    sid = "RIS-3"
    h = station(make_user, sid)
    ag = StationAgent(sid, "http://b1", lambda: h["Authorization"].split()[1], str(tmp_path / "s.db"),
                      policy_every_s=0.2, status_every_s=0.2)
    ag.c = client  # TestClient là httpx.Client
    ui = EdgeUI(ag)
    ag.start()
    try:
        icao = f"{uuid.uuid4().int % 0xFFFFFF:06X}"
        t0 = now()
        assert ag.record(adsb(t0, icao=icao))
        assert wait(lambda: ag.central_ok and ag.store.pending() == 0)
        # Trung tâm hỏng (L3): trạm vẫn ghi, màn hình tối thiểu vẫn có vết
        ag.c = httpx.Client(base_url="http://127.0.0.1:9", timeout=0.3)
        assert wait(lambda: ag.central_ok is False)
        t1 = now()
        offline = [adsb(t1 + dt.timedelta(seconds=i), icao=icao, lat=11.17 + i * 1e-4) for i in range(5)]
        for r in offline:
            assert ag.record(r)
        st = json.loads(urllib.request.urlopen(ui.url + "api/state", timeout=3).read())
        assert st["central_reachable"] is False and st["buffered_records"] >= 5
        assert any(x["icao24"] == icao for x in st["adsb"])
        assert "Màn hình tối thiểu" in urllib.request.urlopen(ui.url, timeout=3).read().decode()
        # Trung tâm chạy lại: gửi bù với nhãn thời gian gốc
        ag.c = client
        assert wait(lambda: ag.central_ok and ag.store.pending() == 0)
        assert ag.backfill_total >= 5
        recs = app.state.surveillance.records(("adsb",), t0 - dt.timedelta(seconds=1), t1 + dt.timedelta(seconds=10), key=icao)
        assert [r["backfill"] for r in recs] == [False] + [True] * 5  # bản ghi lúc trung tâm còn chạy gửi trực tiếp
        assert [r["data"]["time"]["tStation"] for r in recs[1:]] == [r["time"]["tStation"] for r in offline]
    finally:
        ag.stop()
        ui.close()
        post(client, h, sid, [status(now())])


def test_policy_applied_and_spectrum_cut(client, app, make_user, tmp_path):
    sid = "RIS-4"
    h = station(make_user, sid)
    _, aud = make_user(__import__("b1.identity.roles", fromlist=["Role"]).Role.AUDITOR)
    ag = StationAgent(sid, "http://b1", lambda: h["Authorization"].split()[1], str(tmp_path / "s.db"),
                      policy_every_s=0.2, status_every_s=0.2)
    ag.c = client
    ag.start()
    try:
        ag.set_link("cellular")
        assert wait(lambda: ag.policy["level"] == "L1" and ag.policy_source == "central")

        def applied():
            st = {x["station_id"]: x for x in client.get("/v1/surveillance/degradation", headers=aud).json()["stations"]}[sid]
            return st["level"] == "L1" and st["policy_applied"] is True and st["video_mode"] == "1080p"
        assert wait(applied)
        ag.set_power("ups", 180)
        assert wait(lambda: ag.policy["level"] == "L4")
        spectrum = {"stream": "spectrum", "time": {"tStation": dt.datetime.now(dt.timezone.utc).isoformat()}, "bandMhz": [2400, 2483.5],
                    "peakDbm": -60}
        assert ag.record(spectrum) is False and ag.state()["dropped"]["spectrum"] == 1
        assert ag.record(adsb(now(), icao="7C0001")) is True  # dữ liệu an toàn không bao giờ cắt
        st = ag.status_record()
        assert st["cameraOn"] is False and st["videoKbps"] == 0 and st["upsMinutesLeft"] == 180
    finally:
        ag.stop()
        post(client, h, sid, [status(now())])
