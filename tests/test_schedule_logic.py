"""Sai logic xếp lịch và hồ sơ (gop-y #13, #14, #29, #37–#44, #53, #57–#59, #61–#63, #65, #66, #72)."""
from __future__ import annotations

import datetime as dt
import uuid

import pytest
import sqlalchemy as sa

from b1.audit.service import SYSTEM
from b1.scheduling.calendar import TZ, Params, last_run_before, param_problem
from b1.scheduling.service import ItemIn
from tests.test_area import WIDE, square, window
from tests.test_area import body as area_body
from tests.test_schedule_safety import approve, ct, day, open_blocks, submit


@pytest.fixture(autouse=True)
def clean(app):
    with app.state.engine.begin() as c:
        c.execute(sa.text("TRUNCATE scheduling.request_item, scheduling.flight_request, scheduling.block_reason, "
                          "scheduling.scheduling_run, scheduling.param, scheduling.queue_counter, operations.flight"))


def post(client, o, days=(20,), slots=(0,), block="block-1", **over):
    b = {"aircraft_id": o["aircraft_id"], "pilot_id": o["pilot_id"], "priority_group": 3, "bvlos": True, "block_ids": [block],
         "items": [{"day": d if isinstance(d, str) else day(d), "slot": x} for d in days for x in slots], **over}
    return client.post("/v1/scheduling/requests", json=b, headers=o["customer"])


def get(client, o, rid):
    return client.get(f"/v1/scheduling/requests/{rid}", headers=o["customer"]).json()


def board(client, o):
    return {x["id"]: x for x in client.get("/v1/scheduling/requests?status=provisional,queued,partial&with_missing=true",
                                           headers=o["staff"]).json()["items"]}


def notes(client, o, kind):
    return [n for n in client.get("/v1/notifications", headers=o["customer"]).json()["items"] if n["kind"] == kind]


def monday(weeks: int = 3) -> dt.date:
    d = dt.datetime.now(TZ).date() + dt.timedelta(days=7 * weeks)
    return d - dt.timedelta(days=d.weekday())


def doc(client, o, kind, frm, to, owner=None):
    otype, oid = owner or ("aircraft", o["aircraft_id"])
    d = client.post("/v1/registry/documents", headers=o["customer"], json={
        "owner_type": otype, "owner_id": oid, "kind": kind, "number": f"{kind[:3]}-{uuid.uuid4().hex[:5]}", "valid_from": frm, "valid_to": to}).json()
    assert client.post(f"/v1/registry/documents/{d['id']}/verify", headers=o["staff"], json={"decision": "verified"}).status_code == 200
    return d["id"]


def area_customer(client, onboard):
    """Khách có phạm vi bay ghi trên giấy phép, đủ điều kiện bay khu vực."""
    o = onboard()
    assert client.post(f"/v1/registry/documents/{o['docs']['test_permit']}/verify", headers=o["staff"],
                       json={"decision": "verified", "scope": {"area": WIDE, "ceiling_m": 150}}).status_code == 200
    return o


# --- bảo hiểm và mốc T − 3 (#13, #37) ---------------------------------------------------------------------------------
def test_insurance_missing_counts_once_final_deadline_has_passed(client, app, onboard):
    o = onboard(skip={"insurance"})
    near = post(client, o, days=(1,)).json()
    assert near["status"] == "provisional" and [m["rule"] for m in near["missing"]] == ["INSURANCE"]
    assert approve(client, o, near["id"]).status_code == 409  # không còn "đã xếp" rồi "bị huỷ" trong cùng một phút
    far = post(client, o, days=(20,), slots=(1,)).json()
    assert far["status"] == "queued" and [w["code"] for w in far["warnings"]] == ["INSURANCE_DUE"]
    row = board(client, o)[far["id"]]
    assert row["missing"] == [] and row["insurance_due"] == far["warnings"][0]["due"]


def test_same_day_slot_needs_insurance(app, onboard):
    o = onboard(skip={"insurance"})
    svc = app.state.scheduling
    now = dt.datetime(2027, 3, 1, 9, 0, tzinfo=TZ)
    r, missing = svc.submit(SYSTEM, o["customer_id"], aircraft_id=o["aircraft_id"], pilot_id=o["pilot_id"], priority_group=3, bvlos=True,
                            block_ids=["block-1"], items=[ItemIn(dt.date(2027, 3, 2), 0)], now=now)
    assert [m.rule for m in missing] == ["INSURANCE"]


# --- giấy tờ nối tiếp (#38) -------------------------------------------------------------------------------------------
def test_consecutive_documents_cover_a_multi_day_request(client, onboard):
    o = onboard(skip={"registration_certificate"})
    doc(client, o, "registration_certificate", "2026-01-01T00:00:00Z", f"{day(20)}T23:59:59+07:00")
    r = post(client, o, days=(20, 21)).json()
    assert r["provisional"] and day(21)[8:] in r["missing"][0]["detail"] and day(20)[8:] + "/" not in r["missing"][0]["detail"]
    doc(client, o, "registration_certificate", f"{day(21)}T00:00:00+07:00", "2028-12-31T00:00:00Z")
    assert get(client, o, r["id"])["status"] == "queued"  # đủ là lên số chính thức ngay (#53)
    assert notes(client, o, "queued")


# --- hồ sơ hỏng lúc đang chờ (#65) ------------------------------------------------------------------------------------
def test_waiting_request_with_broken_dossier_is_reported(client, onboard):
    o = onboard()
    r = submit(client, o)
    assert r["status"] == "queued" and get(client, o, r["id"])["missing"] == []
    ct(client, o, "CT-7", False, at="2026-12-01T00:00:00Z")
    assert [m["rule"] for m in get(client, o, r["id"])["missing"]] == ["CONFORMANCE"]
    n = notes(client, o, "dossier_incomplete")
    assert len(n) == 1 and "CT-7" in n[0]["body"]


# --- nhóm ưu tiên khách tự khai (#39), hạng đổi sau khi gửi (#62) --------------------------------------------------------
def test_claimed_priority_group_counts_at_once_and_head_can_change_it(client, onboard):
    a, c = onboard(tier="A"), onboard(tier="C")
    ra = submit(client, a)
    rc = submit(client, c, priority_group=1, priority_basis="Phục vụ cứu nạn, công văn 12")
    pos = lambda: (get(client, a, ra["id"])["queue_position"], get(client, c, rc["id"])["queue_position"])  # noqa: E731
    assert pos() == (2, 1)  # nhóm khách khai được tính ngay (Vu chốt 2026-12-29)
    row = board(client, a)[rc["id"]]
    assert row["priority_group"] == 1 and "công văn 12" in row["priority_basis"]
    url = f"/v1/scheduling/requests/{rc['id']}/priority"
    assert client.post(url, json={"group": 1}, headers=c["customer"]).status_code == 403
    assert client.post(url, json={"group": 3}, headers=c["staff"]).status_code == 200
    assert pos() == (1, 2) and notes(client, c, "priority")


def test_server_requires_a_basis_for_groups_1_and_2(client, onboard):
    o = onboard()
    for group, basis, code in ((1, None, 422), (2, "  ab  ", 422), (2, "Công văn 12", 201), (3, None, 201)):
        r = post(client, o, days=(20 + group,), priority_group=group, priority_basis=basis)
        assert r.status_code == code, r.text
        assert code == 201 or "căn cứ" in r.text


def test_tier_change_applies_to_waiting_requests(client, onboard):
    b, c = onboard(tier="B"), onboard(tier="C")
    rb, rc = submit(client, b), submit(client, c)
    client.patch(f"/v1/registry/customers/{c['customer_id']}", json={"tier": "A"}, headers=c["staff"])
    assert get(client, c, rc["id"])["queue_position"] == 1 and get(client, b, rb["id"])["queue_position"] == 2


# --- hàng chờ (#29, #57, #63) -----------------------------------------------------------------------------------------
def test_position_counts_only_requests_for_the_same_slot(client, onboard):
    a, b = onboard(), onboard()
    submit(client, a, n=20)
    other = submit(client, b, n=21)
    same = submit(client, b, n=20)
    assert other["items"][0]["position"] == 1 and same["items"][0]["position"] == 2


def test_partial_request_without_open_items_leaves_the_queue(client, onboard):
    a, b = onboard(), onboard()
    two = post(client, b, days=(20,), slots=(0, 1)).json()
    approve(client, a, submit(client, a)["id"])
    assert approve(client, b, two["id"]).json()["status"] == "partial"
    x = get(client, b, two["id"])
    assert x["queue_position"] is None and two["id"] not in {r["id"] for r in client.get(
        "/v1/scheduling/requests?status=queued,partial&open=true", headers=a["staff"]).json()["items"]}
    assert client.get("/v1/scheduling/queue", headers=a["staff"]).json()["items"] == []


def test_amended_area_request_becomes_scheduled(client, onboard):
    o = area_customer(client, onboard)
    r = client.post("/v1/area/requests", json=area_body(o, windows=[window(12)]), headers=o["customer"]).json()
    r2 = client.put(f"/v1/area/requests/{r['id']}", json=area_body(windows=[window(13)]), headers=o["customer"])
    assert r2.status_code == 200, r2.text
    assert approve(client, o, r["id"]).json()["status"] == "scheduled"


# --- khung đã kín (#58, #66), hạn mức (#61) ---------------------------------------------------------------------------
def test_grid_and_submit_respect_area_flights(client, onboard):
    a, b = area_customer(client, onboard), onboard()
    r = client.post("/v1/area/requests", json=area_body(a, geometry=square((106.40, 11.18), 400), windows=[window(13, "09:00", "10:00")]),
                    headers=a["customer"]).json()
    assert approve(client, a, r["id"]).json()["status"] == "scheduled"
    grid = {x["slot"]: x for x in client.get(f"/v1/scheduling/availability?start={day(13)}&end={day(13)}", headers=b["customer"]).json()["items"]}
    assert "block-1" not in grid[1]["free_blocks"] and "block-1" in grid[1]["area_blocks"] and "block-1" in grid[0]["free_blocks"]
    x = post(client, b, days=(13,), slots=(1,))
    assert x.status_code == 422 and "chuyến khác giữ" in x.text


def test_submit_refuses_taken_slot(client, onboard):
    a, b = onboard(), onboard()
    approve(client, a, submit(client, a)["id"])
    r = post(client, b)
    assert r.status_code == 422 and "chọn khung khác" in r.text


def test_customer_cannot_hold_a_whole_week(client, onboard):
    o, other = onboard(), onboard()
    m = monday()
    week = [str(m + dt.timedelta(days=i)) for i in range(5)]
    r = post(client, o, days=week, slots=(0, 1, 2, 3))
    assert r.status_code == 422 and "tối đa 8 khung" in r.text
    first = post(client, o, days=week[:2], slots=(0, 1, 2, 3))  # đúng 8 khung
    assert first.status_code == 201, first.text
    assert post(client, o, days=week[2:3]).status_code == 422       # gộp mọi yêu cầu của khách
    assert post(client, other, days=week[2:3]).status_code == 201   # khách khác không bị ảnh hưởng
    assert post(client, o, days=[str(m + dt.timedelta(days=7))]).status_code == 201  # tuần sau tính riêng
    put = lambda v: client.put("/v1/scheduling/params/max_slots_per_customer_week", json={"value": v}, headers=o["staff"]).status_code  # noqa: E731
    assert put(20) == 422 and put(0) == 422 and put("9") == 422 and put(3) == 200
    # hạ hạn mức sau khi đã nộp: lúc duyệt chỉ xếp tới hạn mức mới
    got = approve(client, o, first.json()["id"]).json()
    st = [(i["status"], i["last_reason"]) for i in got["items"]]
    assert st.count(("scheduled", None)) == 3 and st.count(("not_scheduled", "QUOTA")) == 5


def test_area_flights_over_a_block_count_toward_the_weekly_maximum(client, onboard):
    """#75: bay khu vực chạm khối chiếm khung của khối đó, tính chung một mức với bay hành lang."""
    o = area_customer(client, onboard)
    n0 = (monday() - dt.datetime.now(TZ).date()).days
    near, far = square((106.40, 11.18), 400), None
    full = lambda n: [window(n, "06:00", "10:00"), window(n, "10:00", "14:00"), window(n, "14:00", "18:00")]  # noqa: E731  4 khung mỗi ngày
    ask = lambda ws, g=near: client.post("/v1/area/requests", headers=o["customer"],  # noqa: E731
                                         json=area_body(o, windows=ws, **({"geometry": g} if g else {})))
    r = ask(full(n0) + full(n0 + 1))
    assert r.status_code == 201, r.text
    over = ask([window(n0 + 2, "09:00", "10:00")])
    assert over.status_code == 422 and "mỗi khách tối đa 8 khung" in over.text and "đang giữ 8, xin thêm 1" in over.text
    chk = client.post("/v1/area/check", headers=o["customer"], json={k: v for k, v in area_body(
        o, geometry=near, windows=[window(n0 + 2, "09:00", "10:00")]).items() if k not in ("pilot_id", "priority_group", "bvlos")}).json()
    assert not chk["ok"] and any("tối đa 8 khung" in x for x in chk["problems"])
    assert post(client, o, days=(n0 + 3,)).status_code == 422               # gộp với bay hành lang trên cùng khối
    assert ask([window(n0 + 2, "09:00", "10:00")], far).status_code == 201  # vùng không chạm khối nào: không tính
    assert ask([window(n0 + 7, "09:00", "10:00")]).status_code == 201       # tuần sau tính riêng
    # điều chỉnh yêu cầu không tính chính nó hai lần, nhưng không vượt được mức
    amend = lambda ws: client.put(f"/v1/area/requests/{r.json()['id']}", headers=o["customer"], json=area_body(geometry=near, windows=ws))  # noqa: E731
    assert amend(full(n0 + 1) + full(n0 + 2)).status_code == 200
    assert amend(full(n0 + 1) + full(n0 + 2) + full(n0 + 3)).status_code == 422
    # hạ mức sau khi nộp: lúc duyệt chỉ xếp tới mức mới
    assert client.put("/v1/scheduling/params/max_slots_per_customer_week", json={"value": 4}, headers=o["staff"]).status_code == 200
    st = [(i["status"], i["last_reason"]) for i in approve(client, o, r.json()["id"]).json()["items"] if i["last_reason"] != "AMENDED"]
    assert st.count(("scheduled", None)) == 3 and st.count(("not_scheduled", "QUOTA")) == 3


def test_holiday_param_is_validated():
    p = Params()
    assert param_problem("holidays", ["2027-01-01"], p) is None
    assert param_problem("holidays", ["01/01/2027"], p) and param_problem("holidays", "2027-01-01", p)


# --- định danh phương tiện, sửa phương tiện (#14, #15, #59) ---------------------------------------------------------------
def test_same_aircraft_cannot_be_registered_twice(client, onboard):
    o, b = onboard(), onboard()
    uas = f"thu{uuid.uuid4().hex[:10]}"
    mk = lambda who, u, reg=None: client.post("/v1/registry/aircraft", headers=who["customer"], json={  # noqa: E731
        "uas_id": u, "vn_registration_no": reg, "mtow_kg": 5, "max_speed_ms": 20})
    reg = f"VN-{uuid.uuid4().hex[:8]}"
    r = mk(o, f" {uas} ", reg)
    assert r.status_code == 201 and r.json()["uas_id"] == uas.upper() and r.json()["vn_registration_no"] == reg.upper()
    assert mk(b, uas.upper()).status_code == 409 and mk(b, f"{uas[:4]} {uas[4:]}").status_code == 409
    x = mk(b, f"X{uas}", reg.lower())
    assert x.status_code == 409 and "Số đăng ký" in x.text
    assert client.patch(f"/v1/registry/aircraft/{b['aircraft_id']}", json={"vn_registration_no": reg}, headers=b["customer"]).status_code == 409


def test_customer_edits_and_retires_aircraft(client, onboard):
    o = onboard()
    url = f"/v1/registry/aircraft/{o['aircraft_id']}"
    r = submit(client, o)
    busy = client.patch(url, json={"retired": True}, headers=o["customer"])
    assert busy.status_code == 409 and r["queue_no"] in busy.text
    client.post(f"/v1/scheduling/requests/{r['id']}/cancel", headers=o["customer"])
    assert client.patch(url, json={"retired": True}, headers=o["customer"]).json()["retired"] is True
    assert post(client, o).json()["missing"][0]["detail"].endswith("đã ngừng dùng")
    assert client.patch(url, json={"retired": False}, headers=o["customer"]).status_code == 200


# --- hạn bổ sung hồ sơ (#41, #44) -------------------------------------------------------------------------------------
def test_hold_ends_no_later_than_last_run_before_flight(app, onboard):
    o = onboard(skip={"pilot_licence"})
    now = dt.datetime(2027, 3, 1, 9, 0, tzinfo=TZ)  # thứ Hai
    kw = dict(aircraft_id=o["aircraft_id"], pilot_id=o["pilot_id"], priority_group=3, bvlos=True, block_ids=["block-1"], now=now)
    near, _ = app.state.scheduling.submit(SYSTEM, o["customer_id"], items=[ItemIn(dt.date(2027, 3, 3), 0)], **kw)
    assert near.hold_until == dt.datetime(2027, 3, 2, 16, 0, tzinfo=TZ)
    assert last_run_before(dt.date(2027, 3, 8), Params()) == dt.datetime(2027, 3, 5, 16, 0, tzinfo=TZ)  # thứ Hai: kỳ thứ Sáu trước


def test_expired_provisional_cannot_be_approved(app, client, onboard):
    o = onboard(skip={"device"})
    r = submit(client, o)
    with app.state.engine.begin() as c:
        c.execute(sa.text("UPDATE scheduling.flight_request SET hold_until = now() - interval '1 hour' WHERE id=:i"), {"i": r["id"]})
    client.post(f"/v1/registry/aircraft/{o['aircraft_id']}/verify-device", headers=o["staff"])
    assert board(client, o)[r["id"]]["hold_expired"] is True
    x = approve(client, o, r["id"])
    assert x.status_code == 409 and "quá hạn" in x.text and get(client, o, r["id"])["status"] == "expired"


# --- huỷ, từ chối (#43) -----------------------------------------------------------------------------------------------
def _set_state(app, fid, state, minutes=None):
    with app.state.engine.begin() as c:
        c.execute(sa.text("UPDATE operations.flight SET state=:s WHERE id=:f"), {"s": state, "f": fid})


@pytest.mark.parametrize("act", ["cancel", "reject"])
def test_cancel_keeps_history_and_refuses_while_airborne(app, client, onboard, act):
    o = onboard()
    r = approve(client, o, post(client, o, days=(20, 21)).json()["id"]).json()
    first, second = r["items"]
    call = lambda: client.post(f"/v1/scheduling/requests/{r['id']}/{act}", headers=o["staff"],  # noqa: E731
                               json={"note": "nhường nhiệm vụ"} if act == "reject" else None)
    for st in ("airborne", "cleared"):
        _set_state(app, first["flight_id"], st)
        assert call().status_code == 409
        assert get(client, o, r["id"])["status"] == "scheduled"
        assert client.get(f"/v1/flights/{second['flight_id']}", headers=o["staff"]).json()["state"] == "scheduled"
    _set_state(app, first["flight_id"], "closed")
    assert call().status_code == 200
    its = get(client, o, r["id"])["items"]
    assert [i["status"] for i in its] == ["scheduled", "cancelled"]  # khung đã bay giữ nguyên


# --- tạm ngừng khách hàng (#42, #72) ----------------------------------------------------------------------------------
def test_suspended_customer_is_told_why_on_submit(client, onboard):
    """#77"""
    o = area_customer(client, onboard)
    assert client.patch(f"/v1/registry/customers/{o['customer_id']}", headers=o["staff"],
                        json={"status": "suspended", "status_note": "Chưa nộp báo cáo"}).status_code == 200
    for r in (post(client, o), client.post("/v1/area/requests", json=area_body(o), headers=o["customer"])):
        assert r.status_code == 403 and "tạm ngừng" in r.text and "Chưa nộp báo cáo" in r.text


def test_suspending_needs_a_reason_and_tells_the_customer(client, onboard):
    o = onboard()
    r = submit(client, o)
    url = f"/v1/registry/customers/{o['customer_id']}"
    assert client.patch(url, json={"status": "suspended"}, headers=o["staff"]).status_code == 422
    assert client.patch(url, json={"status": "suspended", "status_note": "Chưa nộp báo cáo tháng 12"}, headers=o["staff"]).status_code == 200
    assert "báo cáo tháng 12" in notes(client, o, "suspended")[0]["body"]
    assert not notes(client, o, "dossier_incomplete")  # một thông báo là đủ
    assert client.get("/v1/registry/customers/me", headers=o["customer"]).json()["status_note"] == "Chưa nộp báo cáo tháng 12"
    assert client.get("/v1/registry/aircraft", headers=o["customer"]).status_code == 200  # vẫn xem được
    d = client.post("/v1/registry/documents", headers=o["customer"], json={"owner_type": "customer", "owner_id": o["customer_id"],
                                                                          "kind": "insurance", "number": "X"})
    assert d.status_code == 403 and "báo cáo tháng 12" in d.text
    assert [m["waiting_on"] for m in board(client, o)[r["id"]]["missing"]] == ["reopen"]
    assert client.patch(url, json={"status": "active"}, headers=o["staff"]).json()["status_note"] is None
    assert notes(client, o, "reactivated")


# --- yêu cầu tranh cùng khung (#40), trùng giờ của chính khách (#19) ----------------------------------------------------
def test_board_lists_rivals_and_submit_warns_overlap(client, onboard):
    a, b = onboard(tier="A"), onboard(tier="C")
    open_blocks(client, a, "block-1", "block-3")
    ra, rb = submit(client, a), submit(client, b)
    rows = board(client, a)
    assert [(x["queue_no"], x["ahead"]) for x in rows[rb["id"]]["rivals"]] == [(ra["queue_no"], True)]
    assert [(x["queue_no"], x["ahead"]) for x in rows[ra["id"]]["rivals"]] == [(rb["queue_no"], False)]
    again = submit(client, a, block="block-3")
    assert [w["code"] for w in again["warnings"]] == ["OVERLAP"] and ra["queue_no"] in again["warnings"][0]["message"]
