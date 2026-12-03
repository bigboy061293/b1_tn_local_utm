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


class FakeAudit:
    def __init__(self):
        self.rows = []

    def record(self, actor, action, **kw):
        self.rows.append((action, kw))


class FakeDss:
    """DSS tối thiểu: lưu OIR, kiểm OVN khi sửa và xoá, trả USS đã đăng ký vùng."""

    def __init__(self):
        self.oirs: dict[str, dict] = {}
        self.calls: list[tuple] = []
        self.posts: list[tuple] = []
        self.foreign: list[dict] = []
        self.fail_next: DssError | None = None
        self.subscribers = [{"uss_base_url": "http://uss2.test", "subscriptions": [{"subscription_id": "s2",
                                                                                     "notification_index": 1}]}]

    def query_oirs(self, vol):
        self.calls.append(("query", vol))
        return [dict(x, ovn=x["ovn"]) for x in self.oirs.values()] + self.foreign

    def put_oir(self, entity_id, params, ovn=None):
        self.calls.append(("put", entity_id, params, ovn))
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
        return {"operational_intent": {"reference": {"ovn": "ovn-foreign-from-uss"}}}

    def uss_post(self, base, path, body):
        self.posts.append((base, path, body))
        return 204


@pytest.fixture
def uss(app):
    from b1.config import Settings

    s = Settings(database_url="postgresql://x/x", uss_enabled=True, uss_base_url="http://b1.test", uss_inset_m=50, terrain_elev_m=25, geoid_undulation_m=0)
    svc = UssService(app.state.sessionmaker, s, operations=FakeOps(), airspace=FakeAirspace(), audit=FakeAudit(), dss=FakeDss())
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
    assert uss.sync(NOW) == {"created": 1, "updated": 0, "ended": 0, "errors": 0}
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


def test_dss_error_is_kept_and_retried(uss):
    dss = uss.dss
    dss.fail_next = DssError(409, "MissingOperationalIntents")
    fid = _flight(uss.operations)
    assert uss.sync(NOW)["errors"] == 1
    [oi] = uss.for_flight(fid)
    assert oi["ovn"] is None and "409" in oi["last_error"]
    assert uss.sync(NOW)["updated"] == 1  # lần sau gửi lại (tạo mới ở DSS vì chưa có OVN)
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
