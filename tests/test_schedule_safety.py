"""An toàn xếp lịch (gop-y #32–#36, #60): trùng phương tiện, trùng người điều khiển, duyệt đồng thời, hồ sơ hỏng sau khi xếp."""
from __future__ import annotations

import datetime as dt
import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
import sqlalchemy as sa

from b1.audit.service import SYSTEM
from b1.identity.roles import Role
from b1.scheduling.calendar import TZ
from tests.conftest import CLEARANCE_BODY


@pytest.fixture(autouse=True)
def clean(app):
    with app.state.engine.begin() as c:
        c.execute(sa.text("TRUNCATE scheduling.request_item, scheduling.flight_request, scheduling.block_reason, "
                          "scheduling.scheduling_run, scheduling.param, scheduling.queue_counter, operations.flight"))


def day(n: int) -> str:
    return str(dt.datetime.now(TZ).date() + dt.timedelta(days=n))


def submit(client, o, n=20, slot=0, block="block-1", **over):
    b = {"aircraft_id": o["aircraft_id"], "pilot_id": o["pilot_id"], "priority_group": 3, "bvlos": True, "block_ids": [block],
         "items": [{"day": day(n), "slot": slot}], **over}
    r = client.post("/v1/scheduling/requests", json=b, headers=o["customer"])
    assert r.status_code == 201, r.text
    return r.json()


def approve(client, o, rid):
    return client.post(f"/v1/scheduling/requests/{rid}/approve", headers=o["staff"])


def open_blocks(client, o, *blocks):
    assert client.put("/v1/scheduling/params/open_blocks", json={"value": list(blocks)}, headers=o["staff"]).status_code == 200


def second_aircraft(client, o) -> str:
    """Phương tiện thứ hai của cùng khách, hồ sơ đủ."""
    uas = f"1596F3YC{uuid.uuid4().int % 10**10:010d}"
    a = client.post("/v1/registry/aircraft", headers=o["customer"], json={
        "uas_id": uas, "mtow_kg": 25, "max_speed_ms": 30, "in_testing": False, "config_ref": "fw", "flight_mgmt_device_id": f"QL-{uas[-6:]}"}).json()
    d = client.post("/v1/registry/documents", headers=o["customer"], json={
        "owner_type": "aircraft", "owner_id": a["id"], "kind": "registration_certificate", "number": uas,
        "valid_from": "2026-01-01T00:00:00Z", "valid_to": "2028-12-31T00:00:00Z"}).json()
    client.post(f"/v1/registry/documents/{d['id']}/verify", headers=o["staff"], json={"decision": "verified"})
    client.post(f"/v1/registry/aircraft/{a['id']}/verify-device", headers=o["staff"])
    for i in range(1, 9):
        ct(client, o, f"CT-{i}", True, aircraft=a["id"])
    return a["id"]


def ct(client, o, test, passed, at="2026-11-01T00:00:00Z", aircraft=None):
    r = client.post(f"/v1/registry/aircraft/{aircraft or o['aircraft_id']}/conformance", headers=o["tech"],
                    json={"test": test, "passed": passed, "tested_at": at})
    assert r.status_code == 201, r.text


def test_same_aircraft_not_scheduled_twice_at_the_same_time(client, onboard):
    o = onboard()
    open_blocks(client, o, "block-1", "block-3")
    a, b = submit(client, o), submit(client, o, block="block-3")
    assert approve(client, o, a["id"]).json()["status"] == "scheduled"
    got = approve(client, o, b["id"]).json()
    assert got["items"][0]["status"] == "not_scheduled" and got["items"][0]["last_reason"] == "AIRCRAFT_BUSY"


def test_same_pilot_not_scheduled_on_two_aircraft_at_the_same_time(client, onboard):
    o = onboard()
    open_blocks(client, o, "block-1", "block-3")
    a, b = submit(client, o), submit(client, o, block="block-3", aircraft_id=second_aircraft(client, o))
    later = submit(client, o, slot=1, block="block-3")
    client.post("/v1/scheduling/runs", headers=o["staff"])
    st = {x["id"]: client.get(f"/v1/scheduling/requests/{x['id']}", headers=o["customer"]).json()["items"][0] for x in (a, b, later)}
    assert st[a["id"]]["status"] == "scheduled" and st[b["id"]]["last_reason"] == "PILOT_BUSY"
    assert st[later["id"]]["status"] == "scheduled"  # khung sau không trùng giờ: vẫn bay được


def test_same_person_registered_by_two_customers_is_one_person(app, client, onboard):
    """#76: trùng mã định danh thống nhất thì là một người, dù hai khách khai riêng (dữ liệu cũ có thể còn dấu cách, chữ thường)."""
    a, b = onboard(), onboard()
    open_blocks(client, a, "block-1", "block-3")
    with app.state.engine.begin() as c:
        for o, v in ((a, "079 abc 011"), (b, "079ABC011")):
            c.execute(sa.text("UPDATE registry.pilot SET unified_id = :v WHERE id = :i"), {"v": v, "i": o["pilot_id"]})
    x, y = submit(client, a), submit(client, b, block="block-3")
    assert approve(client, a, x["id"]).json()["status"] == "scheduled"
    assert approve(client, b, y["id"]).json()["items"][0]["last_reason"] == "PILOT_BUSY"


def test_concurrent_approvals_never_share_a_block(app, client, onboard):
    custs = [onboard() for _ in range(4)]
    for n in range(20, 24):
        ids = [submit(client, c, n=n)["id"] for c in custs]
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(lambda i: app.state.scheduling.approve(SYSTEM, uuid.UUID(i)), ids))
        st = [client.get(f"/v1/scheduling/requests/{i}", headers=c["customer"]).json()["status"] for i, c in zip(ids, custs)]
        assert sorted(st) == ["not_scheduled"] * 3 + ["scheduled"]


def _flight_now(app, client, o) -> str:
    """Chuyến của yêu cầu đã xếp, dời giờ về hiện tại để thử cho phép cất cánh trong khối đang kích hoạt."""
    r = approve(client, o, submit(client, o)["id"]).json()
    fid, now = r["items"][0]["flight_id"], dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    with app.state.engine.begin() as c:
        for t, k in (("operations.flight", "id"), ("scheduling.request_item", "flight_id")):
            c.execute(sa.text(f"UPDATE {t} SET starts_at=:a, ends_at=:b WHERE {k}=:f"),
                      {"a": now + dt.timedelta(minutes=5), "b": now + dt.timedelta(minutes=35), "f": fid})
    return fid


@pytest.mark.parametrize("breaks,rule", [("ct", "CT-2"), ("insurance", "bảo hiểm"), ("suspend", "tạm ngừng"), (None, "")])
def test_takeoff_clearance_rechecks_dossier(app, client, onboard, make_user, live_block, breaks, rule):
    o = onboard()
    fid = _flight_now(app, client, o)
    if breaks == "ct":
        ct(client, o, "CT-2", False, at="2026-12-01T00:00:00Z")
    elif breaks == "insurance":
        client.post(f"/v1/registry/documents/{o['docs']['insurance']}/verify", headers=o["staff"], json={"decision": "rejected", "note": "sai"})
    elif breaks == "suspend":
        client.patch(f"/v1/registry/customers/{o['customer_id']}", headers=o["staff"], json={"status": "suspended", "status_note": "nợ phí"})
    r = client.post(f"/v1/flights/{fid}/takeoff-clearance", headers=make_user(Role.DUTY_SAFETY_OFFICER)[1], json=CLEARANCE_BODY)
    if breaks is None:
        assert r.status_code == 200, r.text
        return
    assert r.status_code == 409
    failed = r.json()["detail"]["failed"]
    assert [x["code"] for x in failed] == ["DOSSIER"] and rule in failed[0]["detail"]


def test_scheduled_flight_with_broken_dossier_is_reported(client, onboard, app):
    o = onboard()
    rid = approve(client, o, submit(client, o)["id"]).json()["id"]
    risk = lambda: [x for x in client.get("/v1/scheduling/at-risk", headers=o["staff"]).json()["items"] if x["request_id"] == rid]  # noqa: E731
    notes = lambda: [n for n in client.get("/v1/notifications", headers=o["customer"]).json()["items"] if n["kind"] == "dossier_at_risk"]  # noqa: E731
    assert risk() == [] and notes() == []
    ct(client, o, "CT-7", False, at="2026-12-01T00:00:00Z")
    assert [(m["rule"], m["detail"], m["waiting_on"]) for m in risk()[0]["missing"]] == [("CONFORMANCE", "CT-7 không đạt", "technician")]
    assert len(notes()) == 1 and "CT-7" in notes()[0]["body"]
    client.post("/v1/scheduling/runs", headers=o["staff"])  # kỳ sau kiểm lại: cùng thiếu sót trong ngày không báo lặp
    assert len(notes()) == 1
    r = client.get(f"/v1/scheduling/requests/{rid}", headers=o["customer"]).json()
    assert r["status"] == "scheduled" and r["block_reasons"][-1]["stage"] == "watch"
    ct(client, o, "CT-7", True, at="2026-12-02T00:00:00Z")
    assert risk() == []
    assert client.get("/v1/scheduling/at-risk", headers=o["customer"]).status_code == 403


def _dossier_notes(client, o):
    return [n for n in client.get("/v1/notifications", headers=o["customer"]).json()["items"] if n["kind"].startswith("dossier_")]


def test_customer_is_told_when_the_dossier_is_complete_again(client, onboard):
    """#83: đủ trở lại thì báo một lần; hỏng lại cùng ngày, cùng lý do vẫn phải báo."""
    o = onboard()
    rid = approve(client, o, submit(client, o)["id"]).json()["id"]
    waiting = submit(client, o, n=21)
    kinds = lambda no: [n["kind"] for n in _dossier_notes(client, o) if n["ref"] == no]  # noqa: E731  mới nhất trước
    sched = client.get(f"/v1/scheduling/requests/{rid}", headers=o["customer"]).json()["queue_no"]
    ct(client, o, "CT-7", True, at="2026-12-01T00:00:00Z")
    assert _dossier_notes(client, o) == []  # chưa từng thiếu thì không báo "đủ trở lại"
    ct(client, o, "CT-7", False, at="2026-12-02T00:00:00Z")
    assert kinds(sched) == ["dossier_at_risk"] and kinds(waiting["queue_no"]) == ["dossier_incomplete"]
    ct(client, o, "CT-7", True, at="2026-12-03T00:00:00Z")
    client.post("/v1/scheduling/runs", headers=o["staff"])
    assert kinds(sched) == ["dossier_restored", "dossier_at_risk"]
    assert kinds(waiting["queue_no"]) == ["dossier_restored", "dossier_incomplete"]
    ct(client, o, "CT-7", False, at="2026-12-04T00:00:00Z")
    assert kinds(sched)[0] == "dossier_at_risk" and len(kinds(sched)) == 3


def test_suspension_sends_one_notice_not_one_per_flight(client, onboard):
    """#82: tạm ngừng chỉ một thông báo kèm lý do; bảng của Trưởng bộ phận ghi việc phải làm là mở lại khách."""
    o = onboard()
    ids = [approve(client, o, submit(client, o, n=n)["id"]).json()["id"] for n in (20, 21)]
    url = f"/v1/registry/customers/{o['customer_id']}"
    assert client.patch(url, json={"status": "suspended", "status_note": "Chưa nộp báo cáo"}, headers=o["staff"]).status_code == 200
    client.post("/v1/scheduling/runs", headers=o["staff"])
    assert _dossier_notes(client, o) == []
    risk = [x for x in client.get("/v1/scheduling/at-risk", headers=o["staff"]).json()["items"] if x["request_id"] in ids]
    assert [[m["waiting_on"] for m in x["missing"]] for x in risk] == [["reopen"], ["reopen"]]
    client.patch(url, json={"status": "active"}, headers=o["staff"])
    assert _dossier_notes(client, o) == []


def test_run_does_not_notify_a_suspended_customer_unless_a_slot_is_lost(client, onboard):
    """#88: yêu cầu đang chờ của khách bị tạm ngừng không sinh thông báo ở mỗi kỳ; khung hết kỳ để xếp thì vẫn báo."""
    o = onboard()
    waiting, last = submit(client, o, n=21), submit(client, o, n=1)
    client.patch(f"/v1/registry/customers/{o['customer_id']}", json={"status": "suspended", "status_note": "Chưa nộp báo cáo"}, headers=o["staff"])
    for _ in range(2):
        client.post("/v1/scheduling/runs", headers=o["staff"])
    ns = client.get("/v1/notifications", headers=o["customer"]).json()["items"]
    assert not [n for n in ns if n["kind"] == "blocked_run"]
    assert [n["ref"] for n in ns if n["kind"] == "not_scheduled"] == [last["queue_no"]]
    r = client.get(f"/v1/scheduling/requests/{waiting['id']}", headers=o["customer"]).json()
    assert r["status"] == "queued" and {b["stage"] for b in r["block_reasons"]} == {"run"}  # lý do chặn vẫn được ghi


def test_recheck_continues_after_final_confirmation(client, onboard, app):
    o = onboard()
    rid = approve(client, o, submit(client, o)["id"]).json()["id"]
    with app.state.engine.begin() as c:
        c.execute(sa.text("UPDATE scheduling.request_item SET final_checked_at = now() WHERE request_id = :r"), {"r": rid})
        c.execute(sa.text("UPDATE registry.document SET status = 'rejected' WHERE id = :d"), {"d": o["docs"]["pilot_licence"]})
    client.post("/v1/scheduling/runs", headers=o["staff"])
    r = client.get(f"/v1/scheduling/requests/{rid}", headers=o["customer"]).json()
    assert r["block_reasons"][-1]["stage"] == "watch" and r["block_reasons"][-1]["rule"] == "PILOT_LICENCE"


@pytest.mark.parametrize("second", [True, False])
def test_two_ct_records_in_the_same_minute_last_recorded_wins(client, onboard, second):
    o = onboard()
    ct(client, o, "CT-5", not second, at="2026-12-01T03:15:40Z")
    ct(client, o, "CT-5", second, at="2026-12-01T03:15:00Z")
    shown = next(r for r in client.get(f"/v1/registry/aircraft/{o['aircraft_id']}/conformance", headers=o["staff"]).json()["items"]
                 if r["test"] == "CT-5")
    e = client.get("/v1/registry/eligibility", headers=o["staff"], params={
        "aircraft_id": o["aircraft_id"], "pilot_id": o["pilot_id"], "start": f"{day(20)}T01:00:00Z", "end": f"{day(20)}T03:00:00Z"}).json()
    assert shown["passed"] is second and e["eligible"] is second
