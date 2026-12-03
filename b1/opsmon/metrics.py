"""Giám sát vận hành (Đặc tả Mục 8.1, bước 7): chỉ số Prometheus, kiểm tra sống và sẵn sàng.

Chỉ số đo đúng các chỉ tiêu Mục 8.1 để Prometheus tính SLO và cảnh báo (quy tắc ở `deploy/monitoring/`):

| Chỉ tiêu | Chỉ số |
|---|---|
| Khả dụng của B1 trong giờ khai thác ≥99,5% | `up`, `b1_ready`, `b1_operating` (có khối đang kích hoạt) |
| Giám sát liên tục ≥99% thời gian hoạt động | `b1_surveillance_ok` (mọi trạm có tín hiệu) trong `b1_operating` |
| Gián đoạn theo dõi trực tiếp ≤30 giây | `b1_live_tracking_gap_seconds` (khoảng giữa hai mẫu của chuyến đang bay) |
| Độ trễ dữ liệu giám sát ≤3 giây | `b1_surveillance_latency_seconds` (giờ trạm → B1 nhận) |
| Độ trễ cảnh báo ≤2,0 giây ở p95 | `b1_alert_latency_seconds` (giờ nguồn của mẫu gây cảnh báo → B1 phát cảnh báo) |
| Độ trễ telemetry tới CSDL ≤1 giây ở p95 | `b1_telemetry_ingest_latency_seconds` (giờ nguồn → đã ghi CSDL) |
| Mất bản ghi ≤0,1% | `b1_telemetry_samples_total{result}`, `b1_station_records_total{result}` |
| Mở phát lại ≤60 giây | `b1_replay_open_seconds` |

Thêm: yêu cầu HTTP theo mẫu đường dẫn, cảnh báo đang mở, chuyến đang theo dõi, mức từng trạm, tình trạng sao lưu, tuổi vòng kiểm
giám sát. Chỉ số theo mẫu đường dẫn và loại, không theo mã chuyến hay người dùng (không lộ dữ liệu, không bùng nhãn).

Đo bằng cách bọc phương thức của các dịch vụ khi dựng ứng dụng (`instrument`), không sửa luồng nghiệp vụ.
"""
from __future__ import annotations

import datetime as dt
import functools
import logging
import threading
import time

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram
from prometheus_client.core import GaugeMetricFamily
from sqlalchemy import text

log = logging.getLogger(__name__)

LEVEL_CODE = {"L0": 0, "L1": 1, "L4": 4, "L2": 2, "unknown": -1}
FAST = (0.05, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0, 10.0, 30.0)
GAP = (0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 30.0, 60.0, 120.0, 300.0)


def _ts(s) -> float | None:
    if not s:
        return None
    if isinstance(s, dt.datetime):
        return s.timestamp()
    return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


class Metrics:
    def __init__(self, version: str):
        self.registry = r = CollectorRegistry()
        self.started = time.time()
        Gauge("b1_build_info", "Phiên bản B1", ["version"], registry=r).labels(version).set(1)
        self.http_requests = Counter("b1_http_requests", "Yêu cầu HTTP", ["method", "route", "status"], registry=r)
        self.http_duration = Histogram("b1_http_request_duration_seconds", "Thời gian xử lý yêu cầu HTTP", ["method", "route"],
                                       buckets=FAST, registry=r)
        self.tel_latency = Histogram("b1_telemetry_ingest_latency_seconds", "Giờ nguồn của mẫu telemetry tới khi ghi xong CSDL",
                                     ["channel"], buckets=FAST, registry=r)
        self.tel_samples = Counter("b1_telemetry_samples", "Mẫu telemetry nhận", ["channel", "result"], registry=r)
        self.gap = Histogram("b1_live_tracking_gap_seconds", "Khoảng giữa hai mẫu liên tiếp của chuyến đang bay", buckets=GAP,
                             registry=r)
        self.alert_latency = Histogram("b1_alert_latency_seconds", "Giờ nguồn của mẫu gây cảnh báo tới lúc B1 phát cảnh báo",
                                       ["kind", "severity"], buckets=FAST, registry=r)
        self.alerts = Counter("b1_alerts_raised", "Cảnh báo phát ra (mở mới hoặc nâng mức)", ["kind", "severity"], registry=r)
        self.surv_latency = Histogram("b1_surveillance_latency_seconds", "Giờ tại trạm RIS tới lúc B1 nhận", ["stream"],
                                      buckets=FAST, registry=r)
        self.st_records = Counter("b1_station_records", "Bản ghi trạm RIS nhận", ["station", "result"], registry=r)
        self.replay = Histogram("b1_replay_open_seconds", "Thời gian mở phát lại một chuyến", buckets=(0.5, 1, 2, 5, 10, 30, 60, 120),
                                registry=r)
        self.monitor_tick_at: float | None = None
        self._last_rx: dict = {}
        self._lock = threading.Lock()

    # ---------- bọc dịch vụ ----------

    def instrument(self, app) -> None:
        st = app.state
        tel, mon, surv, rec = st.telemetry, st.monitor, st.surveillance, st.records
        self._monitor = mon

        ingest = tel.ingest

        @functools.wraps(ingest)
        def tel_ingest(t, samples, channel, backfill=False, t_receive=None):
            res = ingest(t, samples, channel, backfill=backfill, t_receive=t_receive)
            try:
                self._on_telemetry(t, samples, channel, backfill, res)
            except Exception:  # noqa: BLE001  đo lỗi không được làm hỏng nhận dữ liệu
                log.exception("đo telemetry lỗi")
            return res
        tel.ingest = tel_ingest

        track = mon._track_latency

        @functools.wraps(track)
        def mon_track(ev):
            track(ev)
            if ev.get("event") in ("alert.raised", "alert.escalated"):
                self.alerts.labels(ev.get("kind") or "?", ev.get("severity") or "?").inc()
                t0, t1 = _ts(ev.get("t_source")), _ts(ev.get("updated_at"))
                if t0 and t1:
                    self.alert_latency.labels(ev.get("kind") or "?", ev.get("severity") or "?").observe(max(0.0, t1 - t0))
        mon._track_latency = mon_track

        tick = mon.tick

        @functools.wraps(tick)
        def mon_tick(*a, **kw):
            out = tick(*a, **kw)
            self.monitor_tick_at = time.monotonic()
            return out
        mon.tick = mon_tick

        s_ingest = surv.ingest

        @functools.wraps(s_ingest)
        def surv_ingest(station_id, records, backfill=False, t_receive=None):
            t_rx = t_receive or dt.datetime.now(dt.timezone.utc)
            res = s_ingest(station_id, records, backfill=backfill, t_receive=t_rx)
            try:
                bad = {x["index"] for x in res.get("rejected", [])}
                self.st_records.labels(station_id, "rejected").inc(len(bad))
                self.st_records.labels(station_id, "backfill" if backfill else "accepted").inc(res.get("accepted", 0))
                if not backfill:
                    for i, r in enumerate(records):
                        t = _ts(((r or {}).get("time") or {}).get("tStation")) if isinstance(r, dict) and i not in bad else None
                        if t:
                            self.surv_latency.labels(r.get("stream", "?")).observe(max(0.0, t_rx.timestamp() - t))
            except Exception:  # noqa: BLE001
                log.exception("đo bản ghi trạm lỗi")
            return res
        surv.ingest = surv_ingest

        replay = rec.replay

        @functools.wraps(replay)
        def rec_replay(record_id):
            t0 = time.monotonic()
            out = replay(record_id)
            self.replay.observe(time.monotonic() - t0)
            return out
        rec.replay = rec_replay

        self.registry.register(_StateCollector(app, self))

    def _on_telemetry(self, t, samples, channel, backfill, res) -> None:
        now = time.time()
        n_rej, n_ok = len(res.get("rejected", [])), res.get("accepted", 0)
        self.tel_samples.labels(channel, "rejected").inc(n_rej)
        self.tel_samples.labels(channel, "duplicate").inc(res.get("duplicates", 0))
        self.tel_samples.labels(channel, "backfill" if backfill else "accepted").inc(n_ok)
        if backfill or not n_ok:
            return
        bad = {x["index"] for x in res.get("rejected", [])}
        latest = None
        for i, x in enumerate(samples):
            if i in bad or not isinstance(x, dict):
                continue
            ts = _ts(x.get("timeSource"))
            if ts:
                self.tel_latency.labels(channel).observe(max(0.0, now - ts))
                latest = ts if latest is None or ts > latest else latest
        live = (getattr(self, "_monitor", None) and self._monitor.live.get(t.id)) or {}
        if latest is not None:
            with self._lock:
                prev = self._last_rx.get(t.id)
                self._last_rx[t.id] = (latest, now)
                if len(self._last_rx) > 2000:  # quên chuyến im quá 1 giờ
                    for k in [k for k, (_, seen) in self._last_rx.items() if now - seen > 3600]:
                        del self._last_rx[k]
            if prev is not None and latest > prev[0] and live.get("state") == "airborne":
                self.gap.observe(latest - prev[0])


class _StateCollector:
    """Chỉ số trạng thái, tính lúc Prometheus đọc (mỗi 15 giây)."""

    def __init__(self, app, m: Metrics):
        self.app, self.m = app, m

    def describe(self):
        return []

    def collect(self):
        st = self.app.state
        ready = readiness(self.app)
        g = GaugeMetricFamily("b1_ready", "B1 sẵn sàng phục vụ (CSDL, vòng kiểm giám sát, kênh đã cấu hình)")
        g.add_metric([], 1.0 if ready["ok"] else 0.0)
        yield g
        g = GaugeMetricFamily("b1_ready_check", "Từng mục kiểm sẵn sàng", labels=["check"])
        for k, v in ready["checks"].items():
            g.add_metric([k], 1.0 if v["ok"] else 0.0)
        yield g
        if ready["checks"]["database"]["ok"]:
            try:
                yield from self._state(st)
            except Exception:  # noqa: BLE001
                log.exception("đọc trạng thái cho chỉ số lỗi")

    def _state(self, st):
        now = dt.datetime.now(dt.timezone.utc)
        blocks = st.airspace.state(now)
        g = GaugeMetricFamily("b1_operating", "Hành lang đang khai thác (có khối đang kích hoạt)")
        g.add_metric([], 1.0 if any(b["status"] == "active" for b in blocks) else 0.0)
        yield g
        g = GaugeMetricFamily("b1_blocks_active", "Số khối đang kích hoạt")
        g.add_metric([], float(sum(b["status"] == "active" for b in blocks)))
        yield g
        stations = st.surveillance.stations()
        g = GaugeMetricFamily("b1_station_level", "Mức suy giảm của trạm: 0 bình thường, 1 4G/5G, 2 mất trạm, 4 lưu điện, -1 chưa có dữ liệu",
                              labels=["station"])
        for x in stations:
            g.add_metric([x["station_id"]], float(LEVEL_CODE.get(x["level"], -1)))
        yield g
        g = GaugeMetricFamily("b1_surveillance_ok", "Mọi trạm RIS có tín hiệu (không trạm nào mất hoặc chưa có dữ liệu)")
        g.add_metric([], 1.0 if all(x["level"] in ("L0", "L1", "L4") for x in stations) else 0.0)
        yield g
        live = st.monitor.live_flights()
        g = GaugeMetricFamily("b1_live_flights", "Chuyến đang theo dõi", labels=["state"])
        counts: dict[str, int] = {}
        for f in live:
            counts[f.get("state") or "?"] = counts.get(f.get("state") or "?", 0) + 1
        for k, v in counts.items():
            g.add_metric([k], float(v))
        yield g
        g = GaugeMetricFamily("b1_open_alerts", "Cảnh báo đang mở", labels=["kind", "severity"])
        oc: dict[tuple, int] = {}
        for a in st.monitor.alerts(open_only=True, limit=2000):
            oc[(a["kind"], a["severity"])] = oc.get((a["kind"], a["severity"]), 0) + 1
        for (k, s), v in oc.items():
            g.add_metric([k, s], float(v))
        yield g
        g = GaugeMetricFamily("b1_security_findings", "Mục kiểm cấu hình an ninh lúc khởi động (Mục 8.3)", labels=["level"])
        for lv in ("critical", "warn"):
            g.add_metric([lv], float(sum(f.level == lv for f in getattr(st, "security_findings", []))))
        yield g
        bk = st.backup.state()
        g = GaugeMetricFamily("b1_backup_problems", "Số vấn đề sao lưu đang có (Mục 8.2)")
        g.add_metric([], float(len(bk["problems"])))
        yield g
        if bk["wal"]["enabled"] and bk["wal"]["age_s"] is not None:
            g = GaugeMetricFamily("b1_backup_wal_age_seconds", "Tuổi của WAL lưu trữ gần nhất")
            g.add_metric([], float(bk["wal"]["age_s"]))
            yield g


def readiness(app) -> dict:
    st, s = app.state, app.state.settings
    checks: dict[str, dict] = {}
    t0 = time.monotonic()
    try:
        with st.engine.connect() as c:
            c.execute(text("SELECT 1"))
        checks["database"] = {"ok": True, "ms": round((time.monotonic() - t0) * 1000, 1)}
    except Exception as e:  # noqa: BLE001
        checks["database"] = {"ok": False, "error": type(e).__name__}
    m = getattr(st, "metrics", None)
    if s.monitor_background:
        age = None if m is None or m.monitor_tick_at is None else time.monotonic() - m.monitor_tick_at
        up_for = time.time() - m.started if m else 0
        ok = age is not None and age < max(5.0, 10 * s.monitor_tick_s) or (age is None and up_for < 10)
        checks["monitor_loop"] = {"ok": bool(ok), "age_s": None if age is None else round(age, 2)}
    if s.mqtt_url:
        mq = getattr(st, "mqtt", None)
        checks["mqtt"] = {"ok": bool(mq and mq.connected)}
    if s.mavlink_udp_port:
        checks["mavlink"] = {"ok": getattr(st, "mavlink", None) is not None}
    try:
        checks["signing_key"] = {"ok": bool(st.signer.jwks().get("keys"))}
    except Exception as e:  # noqa: BLE001
        checks["signing_key"] = {"ok": False, "error": type(e).__name__}
    return {"ok": all(v["ok"] for v in checks.values()), "checks": checks}
