"""Bước 7, giám sát vận hành: kiểm tra sống, sẵn sàng, chỉ số Prometheus theo chỉ tiêu Mục 8.1."""
from __future__ import annotations

import datetime as dt
import re

from prometheus_client.parser import text_string_to_metric_families

from tests.test_stop_ladder import tel
from tests.test_surveillance import adsb, now, post, station


def scrape(client) -> dict:
    r = client.get("/metrics")
    assert r.status_code == 200, r.text
    out = {}
    for fam in text_string_to_metric_families(r.text):
        for s in fam.samples:
            out.setdefault(s.name, []).append((s.labels, s.value))
    return out


def val(m, name, **labels) -> float:
    return sum(v for lb, v in m.get(name, []) if all(lb.get(k) == x for k, x in labels.items()))


def test_health_and_readiness(client, app, monkeypatch):
    assert client.get("/healthz").json() == {"ok": True}
    # Kiểm thử không chạy vòng nền; một lượt kiểm giám sát vừa xong thì vòng được coi là chạy đều
    app.state.monitor.tick()
    r = client.get("/readyz")
    assert r.status_code == 200, r.text
    assert r.json()["checks"]["database"]["ok"] and r.json()["checks"]["signing_key"]["ok"]
    monkeypatch.setattr(app.state.metrics, "monitor_tick_at", app.state.metrics.monitor_tick_at - 60)
    r = client.get("/readyz")
    assert r.status_code == 503 and not r.json()["checks"]["monitor_loop"]["ok"]


def test_metrics_token(client, app, monkeypatch):
    monkeypatch.setattr(app.state.settings, "metrics_token", "s3cret-token")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer sai"}).status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer s3cret-token"}).status_code == 200


def test_metrics_measure_slo_inputs(client, app, flying, make_user):
    before = scrape(client)
    f = flying()
    t0 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=3)
    tel(client, f, km=2.0, t=t0)                                  # cất cánh
    tel(client, f, km=2.05, t=t0 + dt.timedelta(seconds=2.5))     # khoảng 2,5 s giữa hai mẫu
    tel(client, f, km=2.1, altitude={"value": 400.0, "reference": "AGL"})                            # vượt trần: cảnh báo
    h = station(make_user, "RIS-1")
    post(client, h, "RIS-1", [adsb(now() - dt.timedelta(milliseconds=500), icao="7C0AAA")])
    m = scrape(client)
    assert val(m, "b1_telemetry_samples_total", result="accepted") - val(before, "b1_telemetry_samples_total", result="accepted") == 3
    assert val(m, "b1_telemetry_ingest_latency_seconds_count") - val(before, "b1_telemetry_ingest_latency_seconds_count") == 3
    assert val(m, "b1_live_tracking_gap_seconds_bucket", le="5.0") - val(before, "b1_live_tracking_gap_seconds_bucket", le="5.0") >= 1
    assert val(m, "b1_alert_latency_seconds_count", kind="CEILING") > val(before, "b1_alert_latency_seconds_count", kind="CEILING")
    assert val(m, "b1_surveillance_latency_seconds_bucket", stream="adsb", le="0.75") > val(before, "b1_surveillance_latency_seconds_bucket", stream="adsb", le="0.75")
    assert val(m, "b1_station_records_total", station="RIS-1", result="accepted") >= 1
    assert val(m, "b1_live_flights", state="airborne") >= 1 and val(m, "b1_open_alerts", kind="CEILING") >= 1
    assert val(m, "b1_ready") == 1 and val(m, "b1_operating") == 1
    assert any(lb.get("station") == "RIS-1" for lb, _ in m["b1_station_level"])
    # Mẫu đường dẫn, không có mã chuyến trong nhãn
    routes = {lb["route"] for lb, _ in m["b1_http_requests_total"]}
    assert "/telemetry/v1/flights/{flight_id}/samples" in routes
    assert not any(re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-", r) for r in routes)
