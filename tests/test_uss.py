"""USS hành lang F3548 (bước 8d-1): dựng ý định bay từ chuyến B1, gửi DSS, đổi trạng thái theo chuyến, kết thúc.

DSS giả trong tiến trình (FakeDss) ghi lại các lệnh gọi và cấp OVN như DSS InterUSS. Bài chạy với DSS thật ở
`tests/test_uss.py::test_live_dss` chỉ chạy khi đặt B1_TEST_DSS_URL (môi trường thử InterUSS cục bộ).
"""
from __future__ import annotations

import datetime as dt
import os
import uuid

import pytest

from b1 import geo
from b1.uss.dss import DssError
from b1.uss.service import OVN_HIDDEN, UssService

NOW = dt.datetime(2026, 12, 3, 8, 0, tzinfo=dt.timezone.utc)
# Hai khối vuông khoảng 1 km liền nhau chung cạnh lon=105.83
SQ_A = [[105.82, 21.59], [105.83, 21.59], [105.83, 21.60], [105.82, 21.60], [105.82, 21.59]]
SQ_B = [[105.83, 21.59], [105.84, 21.59], [105.84, 21.60], [105.83, 21.60], [105.83, 21.59]]


def test_inset_ring_moves_every_edge_inward():
    for ring in (SQ_A, list(reversed(SQ_A))):  # cả hai chiều vòng
        pts = geo.inset_ring(ring, 50)
        assert len(pts) == 4
        for p in pts:
            assert geo.in_ring(p, ring)
            assert geo.distance_to_ring_m(p, ring) == pytest.approx(50, abs=0.5)
    # hai khối liền nhau sau khi co cách nhau ~100 m
    a, b = geo.inset_ring(SQ_A, 50), geo.inset_ring(SQ_B, 50)
    gap = (min(x for x, _ in b) - max(x for x, _ in a)) * geo.scale(21.595)[0]
    assert gap == pytest.approx(100, abs=1)


class FakeOps:
    def __init__(self):
        self.flights: dict[uuid.UUID, dict] = {}

    def in_states(self, states):
        return [f for f in self.flights.values() if f["state"] in states]


class FakeAirspace:
    def block_extents(self):
        def blk(ring):
            return {"geometry": {"type": "Polygon", "coordinates": [ring]}, "floor_m": 0, "floor_ref": "AGL",
                    "ceiling_m": 120, "ceiling_ref": "AGL"}
        return {"A": blk(SQ_A), "B": blk(SQ_B)}


class FakeMonitor:
    def __init__(self):
        self.live: dict = {}
        self.open: set = set()
        self.raised: list = []
        self.resolved: list = []

    def is_open(self, fid, kind, subject=None):
        return (fid, kind) in self.open

    def raise_condition(self, c, fid, *a):
        self.raised.append((fid, c.kind, c.data))
        return []

    def resolve_condition(self, fid, kind, subject):
        self.resolved.append((fid, kind))
        return []


class FakeAudit:
    def __init__(self):
        self.rows = []

    def record(self, actor, action, *a, **kw):
        self.rows.append((action, kw))


class FakeDss:
    """DSS tối thiểu: lưu OIR, kiểm OVN khi sửa và xoá, trả USS đã đăng ký vùng."""

    def __init__(self):
        self.oirs: dict[str, dict] = {}
        self.calls: list[tuple] = []
        self.posts: list[tuple] = []
        self.foreign: list[dict] = []
        self.foreign_details: dict[str, dict] = {}
        self.cmsa: list[bool] = []
        self.fail_next: DssError | None = None
        self.subscribers = [{"uss_base_url": "http://uss2.test", "subscriptions": [{"subscription_id": "s2",
                                                                                     "notification_index": 1}]}]

    def query_oirs(self, vol):
        self.calls.append(("query", vol))
        return [dict(x, ovn=x["ovn"]) for x in self.oirs.values()] + self.foreign

    def put_oir(self, entity_id, params, ovn=None, cmsa=False):
        self.calls.append(("put", entity_id, params, ovn))
        self.cmsa.append(cmsa)
        if self.fail_next:
            e, self.fail_next = self.fail_next, None
            raise e
        cur = self.oirs.get(entity_id)
        if (cur is None) != (ovn is None) or (cur and cur["ovn"] != ovn):
            raise DssError(409, "OVN không khớp")
        version = (cur["version"] if cur else 0) + 1
        ref = {"id": entity_id, "ovn": f"ovn-{entity_id[:4]}-{version}", "version": version, "state": params["state"],
               "subscription_id": params.get("subscription_id") or "sub-b1", "uss_base_url": params["uss_base_url"]}
        self.oirs[entity_id] = ref
        return {"operational_intent_reference": ref, "subscribers": self.subscribers}

    def delete_oir(self, entity_id, ovn):
        self.calls.append(("delete", entity_id, ovn))
        cur = self.oirs.get(entity_id)
        if cur is None:
            raise DssError(404, "không có")
        if cur["ovn"] != ovn:
            raise DssError(409, "OVN không khớp")
        del self.oirs[entity_id]
        return {"operational_intent_reference": cur, "subscribers": self.subscribers}

    def uss_get(self, base, path):
        self.calls.append(("uss_get", base, path))
        oid = path.rsplit("/", 1)[1]
        if oid in self.foreign_details:
            return {"operational_intent": self.foreign_details[oid]}
        return {"operational_intent": {"reference": {"id": oid, "ovn": "ovn-foreign-from-uss", "state": "Accepted", "version": 1,
                                                     "manager": "uss2", "uss_base_url": base},
                                       "details": {"volumes": [], "priority": 0}}}

    def uss_post(self, base, path, body):
        self.posts.append((base, path, body))
        return 204


@pytest.fixture
def uss(app):
    from b1.config import Settings

    s = Settings(database_url="postgresql://x/x", uss_enabled=True, uss_base_url="http://b1.test", uss_inset_m=50,
                 terrain_elev_m=25, geoid_undulation_m=0, uss_off_nominal_radius_m=300)
    svc = UssService(app.state.sessionmaker, s, operations=FakeOps(), airspace=FakeAirspace(), audit=FakeAudit(),
                     monitor=FakeMonitor(), dss=FakeDss())
    return svc


def _flight(ops: FakeOps, state="scheduled", blocks=("A",), start=NOW + dt.timedelta(hours=1)):
    fid = uuid.uuid4()
    ops.flights[fid] = {"id": fid, "state": state, "block_ids": list(blocks), "starts_at": start,
                        "ends_at": start + dt.timedelta(minutes=30)}
    return fid


def test_volumes_are_wgs84_inset_and_timed(uss):
    fid = _flight(uss.operations, blocks=("A", "B"))
    vols = uss.volumes(uss.operations.flights[fid])
    assert len(vols) == 2
    v = vols[0]
    assert v["volume"]["altitude_lower"] == {"value": 25.0, "reference": "W84", "units": "M"}
    assert v["volume"]["altitude_upper"]["value"] == 145.0
    assert v["time_start"] == {"value": "2026-12-03T09:00:00Z", "format": "RFC3339"}
    assert v["time_end"]["value"] == "2026-12-03T09:30:00Z"
    lngs = [p["lng"] for p in v["volume"]["outline_polygon"]["vertices"]]
    assert 105.82 < min(lngs) and max(lngs) < 105.83
    box = uss.bounding(vols)
    assert box["volume"]["outline_polygon"]["vertices"][0]["lng"] == min(lngs)


def test_sync_lifecycle_accepted_activated_ended(uss):
    ops, dss, audit = uss.operations, uss.dss, uss.audit
    fid = _flight(ops)
    assert uss.sync(NOW) == {"created": 1, "updated": 0, "ended": 0, "errors": 0, "conflicts": 0}
    [oi] = uss.for_flight(fid)
    assert oi["dss_state"] == "Accepted" and oi["ovn"].endswith("-1") and oi["subscription_id"] == "sub-b1"
    put = [c for c in dss.calls if c[0] == "put"][-1]
    assert put[3] is None and "new_subscription" in put[2] and put[2]["key"] == []
    # thông báo cho USS khác, không cho chính B1
    assert dss.posts[-1][0] == "http://uss2.test" and dss.posts[-1][2]["operational_intent"]["reference"]["id"] == oi["id"]

    assert uss.sync(NOW)["updated"] == 0  # không đổi thì không gửi lại

    ops.flights[fid]["state"] = "cleared"
    assert uss.sync(NOW)["updated"] == 1
    [oi] = uss.for_flight(fid)
    assert oi["dss_state"] == "Activated" and oi["version"] == 2
    put = [c for c in dss.calls if c[0] == "put"][-1]
    assert put[3].endswith("-1") and put[2]["subscription_id"] == "sub-b1" and put[2]["key"] == []  # ý định của mình không vào key

    ops.flights[fid]["block_ids"] = ["A", "B"]  # đổi khối: gửi lại volumes
    assert uss.sync(NOW)["updated"] == 1 and len(uss.for_flight(fid)[0]["volumes"]) == 2

    ops.flights[fid]["state"] = "landed"
    assert uss.sync(NOW)["ended"] == 1
    [oi] = uss.for_flight(fid)
    assert oi["state"] == "Ended" and oi["ended_at"] is not None and dss.oirs == {}
    assert "operational_intent" not in dss.posts[-1][2]
    assert [a for a, _ in audit.rows] == ["uss.operational_intent.create", "uss.operational_intent.update",
                                          "uss.operational_intent.update", "uss.operational_intent.end"]


def test_sync_skips_past_and_far_flights_and_ends_overdue(uss):
    ops = uss.operations
    _flight(ops, start=NOW + dt.timedelta(hours=200))   # ngoài tầm
    _flight(ops, start=NOW - dt.timedelta(hours=2))     # đã qua
    fid = _flight(ops, state="airborne", start=NOW - dt.timedelta(minutes=10))
    assert uss.sync(NOW)["created"] == 1
    assert uss.for_flight(fid)[0]["dss_state"] == "Activated"
    assert uss.sync(NOW + dt.timedelta(hours=1))["ended"] == 1  # quá giờ kết thúc: xoá khỏi DSS


def test_key_includes_other_uss_ovns(uss):
    dss = uss.dss
    dss.foreign = [{"id": "f1", "ovn": "ovn-visible", "uss_base_url": "http://uss2.test"},
                   {"id": "f2", "ovn": OVN_HIDDEN, "uss_base_url": "http://uss3.test"}]
    _flight(uss.operations)
    uss.sync(NOW)
    put = [c for c in dss.calls if c[0] == "put"][-1]
    assert sorted(put[2]["key"]) == ["ovn-foreign-from-uss", "ovn-visible"]
    assert ("uss_get", "http://uss3.test", "/uss/v1/operational_intents/f2") in dss.calls


def test_orphan_intent_of_b1_is_removed(uss):
    """Ý định mang địa chỉ B1 mà CSDL không biết (khôi phục CSDL cũ): B1 xoá khỏi DSS, không đưa vào khoá, không chặn chuyến."""
    dss = uss.dss
    orphan = str(uuid.uuid4())
    dss.oirs[orphan] = {"id": orphan, "ovn": "ovn-orphan", "version": 1, "state": "Activated", "uss_base_url": "http://b1.test"}
    fid = _flight(uss.operations)
    assert uss.sync(NOW)["created"] == 1
    assert ("delete", orphan, "ovn-orphan") in dss.calls and orphan not in dss.oirs
    put = [c for c in dss.calls if c[0] == "put"][-1]
    assert "ovn-orphan" not in put[2]["key"]
    assert any(a == "uss.operational_intent.orphan_removed" for a, _ in uss.audit.rows)
    assert uss.for_flight(fid)


def test_invalid_details_block_planning(uss):
    _foreign(uss.dss, "bad", [[x + 0.05, y] for x, y in SQ_A])   # không giao, nhưng chi tiết sai kiểu
    uss.dss.foreign_details["bad"]["reference"]["state"] = "Flying"
    uss.dss.foreign_details["bad"]["details"]["priority"] = 1.2
    fid = _flight(uss.operations)
    assert uss.sync(NOW)["errors"] == 1
    [oi] = uss.for_flight(fid)
    assert oi["ovn"] is None and "không kiểm được xung đột" in oi["last_error"]
    assert not [c for c in uss.dss.calls if c[0] == "put"]


def test_down_uss(uss):
    """SCD0005: USS khác Down, không trả lời: Accepted thì lập kế hoạch đè lên được, Activated thì chặn."""
    dss = uss.dss
    dss.uss_get = lambda base, path: (_ for _ in ()).throw(OSError("không kết nối"))
    dss.foreign = [{"id": "dn", "ovn": OVN_HIDDEN, "version": 1, "state": "Accepted", "uss_availability": "Down",
                    "uss_base_url": "http://down.test"}]
    fid = _flight(uss.operations)
    assert uss.sync(NOW)["created"] == 1
    assert [c for c in dss.calls if c[0] == "put"][-1][2]["key"] == []
    dss.foreign[0]["state"] = "Activated"
    fid2 = _flight(uss.operations, blocks=("B",))
    assert uss.sync(NOW)["conflicts"] == 1
    assert "dn" in uss.for_flight(fid2)[0]["last_error"] and uss.for_flight(fid)[0]["dss_state"] == "Accepted"
    dss.foreign[0]["uss_availability"] = "Normal"   # không Down mà không trả lời: không kiểm được, báo lỗi
    uss.operations.flights[fid]["state"] = "cleared"
    assert uss.sync(NOW)["errors"] == 2


def test_dss_error_is_kept_and_retried(uss):
    dss = uss.dss
    dss.fail_next = DssError(409, "MissingOperationalIntents")
    fid = _flight(uss.operations)
    assert uss.sync(NOW)["errors"] == 1
    [oi] = uss.for_flight(fid)
    assert oi["ovn"] is None and "409" in oi["last_error"]
    assert uss.sync(NOW)["created"] == 1  # lần sau gửi lại (tạo mới ở DSS vì chưa có OVN)
    [oi] = uss.for_flight(fid)
    assert oi["dss_state"] == "Accepted" and oi["last_error"] is None


def test_end_when_dss_already_forgot(uss):
    fid = _flight(uss.operations)
    uss.sync(NOW)
    uss.dss.oirs.clear()  # DSS mất ý định (vd. hết hạn)
    uss.operations.flights[fid]["state"] = "cancelled"
    assert uss.sync(NOW)["errors"] == 0
    assert uss.for_flight(fid)[0]["state"] == "Ended"


def test_operational_intents_endpoint(app, client, make_user):
    from b1.identity.roles import Role

    _, h = make_user(Role.REGULATOR)
    r = client.get(f"/v1/flights/{uuid.uuid4()}/operational-intents", headers=h)
    assert r.status_code == 200 and r.json() == []
    _, h2 = make_user()
    assert client.get(f"/v1/flights/{uuid.uuid4()}/operational-intents", headers=h2).status_code == 403


def _vol(ring_lnglat=None, circle=None, lo=0.0, hi=100.0, t0="2026-12-03T09:00:00Z", t1="2026-12-03T10:00:00Z"):
    v = {"altitude_lower": {"value": lo, "reference": "W84", "units": "M"},
         "altitude_upper": {"value": hi, "reference": "W84", "units": "M"}}
    if circle:
        (lng, lat), r = circle
        v["outline_circle"] = {"center": {"lat": lat, "lng": lng}, "radius": {"value": r, "units": "M"}}
    else:
        v["outline_polygon"] = {"vertices": [{"lat": la, "lng": lo_} for lo_, la in ring_lnglat[:-1]]}
    return {"volume": v, "time_start": {"value": t0, "format": "RFC3339"}, "time_end": {"value": t1, "format": "RFC3339"}}


def test_volume4d_intersection():
    from b1.uss import geom

    a, b = _vol(SQ_A), _vol(SQ_B)
    assert geom.intersects(a, b)                       # chung cạnh: chạm là giao
    inner = [[105.824, 21.594], [105.826, 21.594], [105.826, 21.596], [105.824, 21.596], [105.824, 21.594]]
    assert geom.intersects(a, _vol(inner))             # nằm hẳn bên trong
    assert not geom.intersects(_vol(SQ_A), _vol([[x + 0.02, y] for x, y in SQ_A]))
    assert not geom.intersects(a, _vol(SQ_A, lo=150, hi=200))
    assert not geom.intersects(a, _vol(SQ_A, t0="2026-12-03T11:00:00Z", t1="2026-12-03T12:00:00Z"))
    kx = geo.scale(21.595)[0]
    assert geom.intersects(a, _vol(circle=((105.83 + 200 / kx, 21.595), 250)))   # tròn chờm sang
    assert not geom.intersects(a, _vol(circle=((105.83 + 300 / kx, 21.595), 250)))


def _foreign(dss, oid, ring, priority=0, state="Accepted", t0="2026-12-03T09:00:00Z", t1="2026-12-03T09:30:00Z"):
    dss.foreign.append({"id": oid, "ovn": OVN_HIDDEN, "version": 1, "uss_base_url": "http://uss2.test"})
    dss.foreign_details[oid] = {"reference": {"id": oid, "ovn": f"ovn-{oid}", "version": 1, "state": state,
                                              "manager": "uss2", "uss_base_url": "http://uss2.test"},
                                "details": {"volumes": [_vol(ring, lo=0, hi=200, t0=t0, t1=t1)], "priority": priority}}


def test_conflict_with_equal_priority_is_not_sent(uss):
    dss, mon = uss.dss, uss.monitor
    _foreign(dss, "c1", SQ_A)
    fid = _flight(uss.operations)
    assert uss.sync(NOW)["conflicts"] == 1
    [oi] = uss.for_flight(fid)
    assert oi["ovn"] is None and oi["last_error"].startswith("xung đột chiến lược") and "c1" in oi["last_error"]
    assert not [c for c in dss.calls if c[0] == "put"]
    assert mon.raised[-1][:2] == (fid, "USS_CONFLICT") and mon.raised[-1][2]["others"][0]["id"] == "c1"
    assert [a for a, _ in uss.audit.rows] == ["uss.operational_intent.conflict"]
    uss.sync(NOW)  # vẫn xung đột: không ghi thêm nhật ký, không phát lại cảnh báo
    assert len(uss.audit.rows) == 1 and len(mon.raised) == 1
    dss.foreign_details["c1"]["reference"]["version"] = 2    # USS kia dời sang khối B
    dss.foreign_details["c1"]["details"]["volumes"] = [_vol(SQ_B, lo=0, hi=200)]
    dss.foreign[0]["version"] = 2
    assert uss.sync(NOW)["created"] == 1
    assert (fid, "USS_CONFLICT") in mon.resolved
    put = [c for c in dss.calls if c[0] == "put"][-1]
    assert put[2]["key"] == ["ovn-c1"]


def test_no_conflict_with_lower_priority_or_other_time(uss):
    uss.s.uss_priority = 10
    _foreign(uss.dss, "low", SQ_A, priority=5)
    _foreign(uss.dss, "later", SQ_A, priority=20, t0="2026-12-03T12:00:00Z", t1="2026-12-03T13:00:00Z")
    fid = _flight(uss.operations)
    assert uss.sync(NOW)["created"] == 1, uss.for_flight(fid)


def test_state_change_does_not_recheck_conflicts(uss):
    fid = _flight(uss.operations)
    uss.sync(NOW)
    _foreign(uss.dss, "newer", SQ_A)  # USS khác chen vào sau (DSS đã nhận vì họ biết OVN của B1)
    uss.operations.flights[fid]["state"] = "cleared"
    assert uss.sync(NOW)["updated"] == 1
    assert uss.for_flight(fid)[0]["dss_state"] == "Activated"


def test_activation_blocked_by_higher_priority(uss):
    fid = _flight(uss.operations)
    uss.sync(NOW)
    _foreign(uss.dss, "boss", SQ_A, priority=9)   # ưu tiên cao hơn chen vào sau
    uss.operations.flights[fid]["state"] = "cleared"
    assert uss.sync(NOW)["conflicts"] == 1
    [oi] = uss.for_flight(fid)
    assert oi["dss_state"] == "Accepted" and "boss" in oi["last_error"]
    assert not uss.ready_for_takeoff(fid)[0]


def test_notification_is_stored_and_reused(uss, app):
    from b1.uss.models import ForeignIntent

    oid = f"n-{uuid.uuid4().hex[:8]}"
    det = {"reference": {"id": oid, "ovn": "ovn-n", "version": 3, "state": "Activated", "manager": "uss2",
                         "uss_base_url": "http://uss2.test"},
           "details": {"volumes": [_vol(SQ_B)], "off_nominal_volumes": [], "priority": 1}}
    uss.on_notification({"operational_intent_id": oid, "operational_intent": det, "subscriptions": []})
    uss.dss.foreign.append({"id": oid, "ovn": OVN_HIDDEN, "version": 3, "uss_base_url": "http://uss2.test"})
    _flight(uss.operations)
    uss.sync(NOW)
    assert not [c for c in uss.dss.calls if c[0] == "uss_get"]  # dùng bản đã nhận, không hỏi lại
    assert [c for c in uss.dss.calls if c[0] == "put"][-1][2]["key"] == ["ovn-n"]
    uss.on_notification({"operational_intent_id": oid, "subscriptions": []})
    with app.state.sessionmaker() as s:
        assert s.get(ForeignIntent, oid).deleted_at is not None


def test_nonconforming_and_contingent(uss):
    ops, mon, dss = uss.operations, uss.monitor, uss.dss
    fid = _flight(ops, state="airborne", start=NOW - dt.timedelta(minutes=5))
    uss.sync(NOW)
    mon.live[fid] = {"lat": 21.595, "lon": 105.835, "alt_amsl": 80.0, "ground_speed": 12.0, "track": 90.0,
                     "t_source": "2026-12-03T08:00:00+00:00", "conformance": "nonconforming"}
    assert uss.sync(NOW)["updated"] == 1
    [oi] = uss.for_flight(fid)
    assert oi["dss_state"] == "Nonconforming"
    circ = oi["off_nominal_volumes"][0]["volume"]["outline_circle"]
    assert circ["center"] == {"lat": 21.595, "lng": 105.835} and circ["radius"]["value"] == 300
    put = [c for c in dss.calls if c[0] == "put"][-1]
    assert len(put[2]["extents"]) == 2  # khối A + vùng ngoài kế hoạch
    st, body = uss.telemetry(uuid.UUID(oi["id"]))
    assert st == "ok" and body["telemetry"]["position"]["altitude"]["value"] == 80.0
    assert body["telemetry"]["time_measured"]["value"] == "2026-12-03T08:00:00Z"
    assert uss.details(uss.get(uuid.UUID(oi["id"])))["details"]["off_nominal_volumes"] == oi["off_nominal_volumes"]

    kx = geo.scale(21.595)[0]
    mon.live[fid]["lon"] = 105.835 + 100 / kx           # dời 100 m < nửa bán kính: không gửi lại
    assert uss.sync(NOW)["updated"] == 0
    mon.live[fid]["lon"] = 105.835 + 200 / kx           # dời 200 m: dời vùng
    assert uss.sync(NOW)["updated"] == 1

    assert dss.cmsa[-1] is True  # vào Nonconforming cần phạm vi giám sát tuân thủ
    mon.open.add((fid, "BOUNDARY"))
    uss.sync(NOW)
    assert uss.for_flight(fid)[0]["dss_state"] == "Contingent"
    mon.open.clear()
    mon.live[fid]["conformance"] = "conforming"
    uss.sync(NOW)
    [oi] = uss.for_flight(fid)
    assert oi["dss_state"] == "Activated" and oi["off_nominal_volumes"] == []
    assert uss.telemetry(uuid.UUID(oi["id"]))[0] == "nominal"


@pytest.fixture
def uss_api(app, uss, tmp_path):
    """Bật API USS trên app dùng chung, với khoá công khai thử cho token hệ sinh thái."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from b1.uss.auth import EcosystemVerifier

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = tmp_path / "eco.pem"
    pem.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    s = app.state.settings.model_copy(update={"uss_enabled": True, "uss_public_key_file": str(pem),
                                              "uss_base_url": "http://b1.test"})
    # starlette State giữ thuộc tính trong _state: đổi và trả lại tay (monkeypatch không trả lại đúng trên mọi phiên bản)
    saved = {k: getattr(app.state, k) for k in ("settings", "uss_verifier", "uss")}
    app.state.settings, app.state.uss_verifier, app.state.uss = s, EcosystemVerifier(s), uss

    def tok(scope="utm.strategic_coordination", aud="b1.test", sub="uss2"):
        import time

        import jwt
        now = int(time.time())
        return {"Authorization": "Bearer " + jwt.encode({"sub": sub, "aud": aud, "scope": scope, "iss": "eco", "iat": now,
                                                         "exp": now + 300}, key, algorithm="RS256")}
    yield tok
    for k, v in saved.items():
        setattr(app.state, k, v)


def test_uss_api_auth_and_details(client, uss, uss_api):
    fid = _flight(uss.operations)
    uss.sync(NOW)
    oid = uss.for_flight(fid)[0]["id"]
    assert client.get(f"/uss/v1/operational_intents/{oid}").status_code == 401
    assert client.get(f"/uss/v1/operational_intents/{oid}", headers=uss_api(aud="other")).status_code == 401
    assert client.get(f"/uss/v1/operational_intents/{oid}", headers=uss_api(scope="utm.constraint_processing")).status_code == 403
    r = client.get(f"/uss/v1/operational_intents/{oid}", headers=uss_api())
    assert r.status_code == 200
    ref = r.json()["operational_intent"]["reference"]
    assert ref["id"] == oid and ref["state"] == "Accepted" and ref["ovn"]
    assert client.get(f"/uss/v1/operational_intents/{uuid.uuid4()}", headers=uss_api()).status_code == 404
    # telemetry cần phạm vi giám sát tuân thủ; ý định đang theo kế hoạch thì 409
    assert client.get(f"/uss/v1/operational_intents/{oid}/telemetry", headers=uss_api()).status_code == 403
    assert client.get(f"/uss/v1/operational_intents/{oid}/telemetry",
                      headers=uss_api(scope="utm.conformance_monitoring_sa")).status_code == 409


def test_uss_api_notifications_and_reports(client, app, uss_api):
    from b1.uss.models import ForeignIntent

    oid = f"api-{uuid.uuid4().hex[:8]}"
    body = {"operational_intent_id": oid, "subscriptions": [{"subscription_id": "s", "notification_index": 1}],
            "operational_intent": {"reference": {"id": oid, "ovn": "o1", "version": 1, "state": "Accepted", "manager": "uss2",
                                                 "uss_base_url": "http://uss2.test"},
                                   "details": {"volumes": [_vol(SQ_A)], "priority": 0}}}
    assert client.post("/uss/v1/operational_intents", json=body, headers=uss_api()).status_code == 204
    with app.state.sessionmaker() as s:
        assert s.get(ForeignIntent, oid).ovn == "o1"
    bad = {**body, "operational_intent": {"reference": {"id": oid}}}
    assert client.post("/uss/v1/operational_intents", json=bad, headers=uss_api()).status_code == 400
    r = client.post("/uss/v1/reports", json={"exchange": {"url": "x"}}, headers=uss_api())
    assert r.status_code == 201 and r.json()["report_id"]


def test_uss_api_off_by_default(client, make_token):
    r = client.get(f"/uss/v1/operational_intents/{uuid.uuid4()}", headers={"Authorization": f"Bearer {make_token('x')}"})
    assert r.status_code == 401 and "chưa bật" in r.json()["detail"]


def test_ready_for_takeoff(uss):
    fid = _flight(uss.operations)
    assert uss.ready_for_takeoff(fid) == (False, "ý định bay chưa được DSS nhận: chưa gửi được lên DSS")
    _foreign(uss.dss, "blk", SQ_A)
    uss.sync(NOW)
    ok, why = uss.ready_for_takeoff(fid)
    assert not ok and why.startswith("ý định bay chưa được DSS nhận: xung đột chiến lược")
    uss.dss.foreign.clear()
    uss.sync(NOW)
    assert uss.ready_for_takeoff(fid)[0]


def test_posture_flags_uss_dummy_auth():
    from b1.config import Settings
    from b1.security.posture import check

    ids = {f.id for f in check(Settings(database_url="postgresql://x/x", uss_enabled=True, uss_auth_kind="dummy"))}
    assert {"uss.dummy_auth", "uss.verify", "uss.dss_url.tls"} <= ids


@pytest.mark.skipif(not os.environ.get("B1_TEST_DSS_URL"), reason="cần DSS InterUSS cục bộ (B1_TEST_DSS_URL)")
def test_live_dss(app):
    """Gửi, kích hoạt rồi xoá một ý định bay ở DSS InterUSS thật (dummy-oauth)."""
    from b1.config import Settings
    from b1.uss.dss import DssClient

    s = Settings(database_url="postgresql://x/x", uss_enabled=True, dss_url=os.environ["B1_TEST_DSS_URL"],
                 dss_audience=os.environ.get("B1_TEST_DSS_AUDIENCE"), uss_auth_kind="dummy",
                 uss_token_url=os.environ.get("B1_TEST_USS_TOKEN_URL", "http://localhost:8085/token"),
                 uss_client_id="uss_b1", uss_base_url="http://b1.test")
    ops = FakeOps()
    svc = UssService(app.state.sessionmaker, s, operations=ops, airspace=FakeAirspace(), audit=FakeAudit(), dss=DssClient(s))
    now = dt.datetime.now(dt.timezone.utc)
    fid = _flight(ops, start=now + dt.timedelta(minutes=5))
    assert svc.sync(now)["created"] == 1, svc.for_flight(fid)
    ops.flights[fid]["state"] = "cleared"
    assert svc.sync(now)["updated"] == 1, svc.for_flight(fid)
    oid = svc.for_flight(fid)[0]["id"]
    assert svc.dss.get_oir(oid)["state"] == "Activated"
    ops.flights[fid]["state"] = "landed"
    assert svc.sync(now)["ended"] == 1
    with pytest.raises(DssError) as e:
        svc.dss.get_oir(oid)
    assert e.value.status == 404


# ---------- giao diện kiểm thử flight_planning/v1 ----------

def _plan(usage="Planned", uas="Nominal", ring=SQ_A, priority=0, start=NOW + dt.timedelta(minutes=10), minutes=30, rid=None):
    t0 = start.isoformat().replace("+00:00", "Z")
    t1 = (start + dt.timedelta(minutes=minutes)).isoformat().replace("+00:00", "Z")
    return {"request_id": rid or uuid.uuid4().hex, "execution_style": "IfAllowed",
            "flight_plan": {"basic_information": {"usage_state": usage, "uas_state": uas, "area": [_vol(ring, t0=t0, t1=t1)]},
                            "astm_f3548_21": {"priority": priority}}}


def test_flight_planning_lifecycle(uss):
    from b1.uss.testing import FlightPlanningTester

    t, pid = FlightPlanningTester(uss), uuid.uuid4()
    r = t.upsert(pid, _plan(), now=NOW)
    assert r["planning_result"] == "Completed" and r["flight_plan_status"] == "Planned", r
    [oi] = [o for o in uss.dss.oirs.values()]
    assert oi["state"] == "Accepted"
    assert uss.sync(NOW)["ended"] == 0          # vòng đồng bộ chuyến B1 không đụng kế hoạch thử
    assert t.upsert(pid, _plan(usage="InUse"), now=NOW)["flight_plan_status"] == "OkToFly"
    assert t.upsert(pid, _plan(usage="InUse", uas="Contingent"), now=NOW)["flight_plan_status"] == "OffNominal"
    assert list(uss.dss.oirs.values())[0]["state"] == "Contingent"
    assert t.delete(pid) == {"planning_result": "Completed", "flight_plan_status": "Closed", "includes_advisories": "Unknown"}
    assert uss.dss.oirs == {}


def test_flight_planning_rejects_conflict_invalid_and_hypothetical(uss):
    from b1.uss.testing import FlightPlanningTester

    t = FlightPlanningTester(uss)
    _foreign(uss.dss, "hi", SQ_A, priority=5, t0="2026-12-03T08:00:00Z", t1="2026-12-03T09:00:00Z")
    r = t.upsert(uuid.uuid4(), _plan(priority=0), now=NOW)
    assert r["planning_result"] == "Rejected" and r["flight_plan_status"] == "NotPlanned" and "hi" in r["notes"]
    assert t.upsert(uuid.uuid4(), _plan(priority=7), now=NOW)["planning_result"] == "Completed"  # ưu tiên cao hơn
    past = _plan(start=NOW - dt.timedelta(hours=2))
    assert t.upsert(uuid.uuid4(), past, now=NOW)["planning_result"] == "Rejected"
    far = _plan(start=NOW + dt.timedelta(days=40))
    assert t.upsert(uuid.uuid4(), far, now=NOW)["planning_result"] == "Rejected"
    h = _plan(ring=[[x + 0.05, y] for x, y in SQ_A])
    h["execution_style"] = "Hypothetical"
    n = len(uss.dss.oirs)
    assert t.upsert(uuid.uuid4(), h, now=NOW)["planning_result"] == "Completed" and len(uss.dss.oirs) == n
    # cùng request_id trả lại phản hồi cũ
    p = _plan(ring=SQ_B, rid="same")
    pid = uuid.uuid4()
    assert t.upsert(pid, p, now=NOW) == t.upsert(pid, p, now=NOW)


def test_flight_planning_clear_area(uss):
    from b1.uss.testing import FlightPlanningTester

    t = FlightPlanningTester(uss)
    t.upsert(uuid.uuid4(), _plan(ring=SQ_A), now=NOW)
    t.upsert(uuid.uuid4(), _plan(ring=[[x + 0.05, y] for x, y in SQ_A]), now=NOW)
    out = t.clear_area(_vol(SQ_A, lo=0, hi=1000, t0="2026-12-03T00:00:00Z", t1="2026-12-04T00:00:00Z"))
    assert out == {"outcome": {"success": True}}
    assert len(uss.dss.oirs) == 1   # kế hoạch ở xa vùng cần dọn vẫn còn


def test_user_notifications_for_conflicts(uss):
    """SCD0090: B1 đi tiếp dù giao với ý định ưu tiên thấp hơn; SCD0095: USS khác chen vào vùng của B1."""
    uss.s.uss_priority = 5
    _foreign(uss.dss, f"low-{uuid.uuid4().hex[:6]}", SQ_A, priority=1)   # id mới: bảng foreign_intent dùng chung giữa các bài
    fid = _flight(uss.operations)
    uss.sync(NOW)
    assert uss.user_notifications[-1]["kind"] == "conflict_by_self" and uss.user_notifications[-1]["conflicts"] == "Single"
    oid = f"n2-{uuid.uuid4().hex[:6]}"
    det = {"reference": {"id": oid, "ovn": "o", "version": 1, "state": "Accepted", "manager": "uss2",
                         "uss_base_url": "http://uss2.test"},
           "details": {"volumes": [_vol(SQ_A, t0="2026-12-03T09:00:00Z", t1="2026-12-03T09:10:00Z")], "priority": 9}}
    uss.on_notification({"operational_intent_id": oid, "operational_intent": det, "subscriptions": []})
    n = uss.user_notifications[-1]
    assert n["kind"] == "conflict_by_other" and n["flight_id"] == str(fid) and oid in n["text"]
    assert uss.monitor.raised[-1][:2] == (fid, "USS_CONFLICT_BY_OTHER")


def test_versioning_and_user_notifications_api(client, app, uss, uss_api):
    s = app.state.settings.model_copy(update={"uss_test_interface": True})
    app.state.settings = s   # uss_api trả lại settings cũ khi xong
    r = client.get("/versioning/versions/b1", headers=uss_api(scope="interuss.versioning.read_system_versions"))
    assert r.status_code == 200 and r.json()["system_version"] == app.version
    uss.notify_user(uuid.uuid4(), "conflict_by_other", 2, "x")
    r = client.get("/flight_planning/v1/user_notifications?after=2000-01-01T00:00:00Z&before=2100-01-01T00:00:00Z",
                   headers=uss_api(scope="interuss.flight_planning.plan"))
    assert r.status_code == 200 and r.json()["user_notifications"][-1]["conflicts"] == "Multiple"
