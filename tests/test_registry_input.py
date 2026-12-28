"""Nhập liệu, sửa sai, thông báo (gop-y #16, #17, #23, #25, #31, #45–#52, #55, #64, #68, #69)."""
from __future__ import annotations

import datetime as dt
import uuid

import pytest
import sqlalchemy as sa

from b1.registry.api import uas_id_warning
from tests.test_area import WIDE
from tests.test_area import body as area_body
from tests.test_schedule_logic import board, day, get, notes, post
from tests.test_schedule_safety import approve, ct, second_aircraft, submit

NOW = dt.datetime.now(dt.timezone.utc)


@pytest.fixture(autouse=True)
def clean(app):
    with app.state.engine.begin() as c:
        c.execute(sa.text("TRUNCATE scheduling.request_item, scheduling.flight_request, scheduling.block_reason, "
                          "scheduling.scheduling_run, scheduling.param, scheduling.queue_counter, operations.flight"))


def new_aircraft(client, o, **over):
    b = {"uas_id": f"T{uuid.uuid4().hex[:12]}", "mtow_kg": 5, "max_speed_ms": 20, **over}
    return client.post("/v1/registry/aircraft", headers=o["customer"], json=b)


def new_doc(client, o, kind="insurance", owner=None, **over):
    otype, oid = owner or ("customer", o["customer_id"])
    return client.post("/v1/registry/documents", headers=o["customer"],
                       json={"owner_type": otype, "owner_id": oid, "kind": kind, "number": f"N-{uuid.uuid4().hex[:6]}", **over})


def verify(client, o, did, decision="verified", note=None):
    return client.post(f"/v1/registry/documents/{did}/verify", headers=o["staff"], json={"decision": decision, "note": note})


def test_rejected_document_tells_the_customer_why(client, onboard):
    o = onboard()
    d = new_doc(client, o).json()
    verify(client, o, d["id"], "rejected", "Ảnh mờ, không đọc được số")
    n = notes(client, o, "document_rejected")
    assert len(n) == 1 and "Bảo hiểm" in n[0]["title"] and "Ảnh mờ" in n[0]["body"]


def test_unusable_documents_are_refused(client, onboard):
    o = onboard()
    past, later = (NOW - dt.timedelta(days=10)).isoformat(), (NOW + dt.timedelta(days=100)).isoformat()
    assert "đã hết hiệu lực" in new_doc(client, o, valid_to=past).text
    assert "phải sau ngày" in new_doc(client, o, valid_from=later, valid_to=later).text
    assert "người điều khiển" in new_doc(client, o, kind="pilot_licence").text
    assert "phương tiện" in new_doc(client, o, kind="registration_certificate").text
    assert new_doc(client, o, kind="test_permit", owner=("aircraft", o["aircraft_id"])).status_code == 201


def test_old_document_with_wrong_owner_cannot_be_verified(app, client, onboard):
    o = onboard()
    d = new_doc(client, o).json()
    with app.state.engine.begin() as c:
        c.execute(sa.text("UPDATE registry.document SET kind='pilot_licence' WHERE id=:i"), {"i": d["id"]})
    assert verify(client, o, d["id"]).status_code == 409


def test_same_registration_number_not_verified_for_two_aircraft(client, onboard):
    o = onboard()
    second = new_aircraft(client, o).json()["id"]
    a = new_doc(client, o, "registration_certificate", ("aircraft", o["aircraft_id"]), number=(n := f"DK-{uuid.uuid4().hex[:6]}")).json()
    b = new_doc(client, o, "registration_certificate", ("aircraft", second), number=n.lower() + " ").json()
    assert verify(client, o, a["id"]).status_code == 200
    r = verify(client, o, b["id"])
    assert r.status_code == 409 and "đã xác nhận cho phương tiện" in r.text
    assert verify(client, o, a["id"], "rejected", "nhầm máy").status_code == 200 and verify(client, o, b["id"]).status_code == 200


def test_head_revokes_wrong_confirmations(client, onboard):
    o = onboard()
    rid = approve(client, o, submit(client, o)["id"]).json()["id"]
    assert verify(client, o, o["docs"]["insurance"], "rejected").status_code == 422  # phải có lý do
    assert verify(client, o, o["docs"]["insurance"], "rejected", "xác nhận nhầm").status_code == 200
    r = client.post(f"/v1/registry/aircraft/{o['aircraft_id']}/unverify-device", headers=o["staff"], json={"note": "sai mã thiết bị"})
    assert r.status_code == 200 and r.json()["flight_mgmt_device_verified"] is False
    assert notes(client, o, "device_unverified") and "rút lại" in notes(client, o, "document_rejected")[0]["title"]
    risk = [x for x in client.get("/v1/scheduling/at-risk", headers=o["staff"]).json()["items"] if x["request_id"] == rid]
    assert {m["rule"] for m in risk[0]["missing"]} == {"FLIGHT_MGMT_DEVICE"}  # bảo hiểm chỉ tính từ mốc T − 3
    mine = client.get(f"/v1/scheduling/requests?customer_id={o['customer_id']}", headers=o["staff"]).json()["items"]
    assert [x["id"] for x in mine] == [rid]


def test_one_device_for_one_aircraft(client, onboard):
    o = onboard()
    dev = client.get(f"/v1/registry/aircraft/{o['aircraft_id']}", headers=o["customer"]).json()["flight_mgmt_device_id"]
    b = new_aircraft(client, o, flight_mgmt_device_id=f" {dev.lower()} ").json()
    assert any("đang gắn với" in w for w in b["warnings"])
    r = client.post(f"/v1/registry/aircraft/{b['id']}/verify-device", headers=o["staff"])
    assert r.status_code == 409 and "đã xác nhận cho phương tiện" in r.text


@pytest.mark.parametrize("over", [{"model": "x" * 150}, {"flight_mgmt_device_id": "x" * 80}, {"mtow_kg": 999999}, {"uas_id": "ab*c"},
                                  {"uas_id": "a b"}, {"config_ref": "x" * 120}])
def test_bad_aircraft_input_is_refused_not_500(client, onboard, over):
    assert new_aircraft(client, onboard(), **over).status_code == 422


def test_uas_id_format_is_only_a_warning():
    assert uas_id_warning("1581F" + "A" * 15) is None and uas_id_warning("MFR15ABCDE"[:4] + "5ABCDE") is None
    assert uas_id_warning("THUA26120001") and uas_id_warning("1581F5FHD")


def test_pilot_name_and_unified_id(client, onboard):
    o = onboard()
    mk = lambda **b: client.post("/v1/registry/pilots", headers=o["customer"], json=b)  # noqa: E731
    assert mk(full_name="   ").status_code == 422
    assert mk(full_name="  Lê   Bay ", unified_id=" 079A ").json()["full_name"] == "Lê Bay"
    assert mk(full_name="Người khác", unified_id="079a").status_code == 409


def test_pilot_of_another_customer_is_refused(client, onboard):
    a, b = onboard(), onboard()
    r = post(client, a, pilot_id=b["pilot_id"])
    assert r.status_code == 422 and "người điều khiển không thuộc" in r.text


def test_conformance_batch_and_correction(client, onboard):
    o = onboard(skip={"CT-1", "CT-2", "CT-3"})
    url = f"/v1/registry/aircraft/{o['aircraft_id']}/conformance"
    b = {"tested_at": (NOW - dt.timedelta(days=1)).isoformat(), "report_ref": "BB-07", "results": [{"test": f"CT-{i}", "passed": i != 3} for i in (1, 2, 3)]}
    assert client.post(f"{url}/batch", headers=o["tech"], json={**b, "report_ref": " "}).status_code == 422
    assert client.post(f"{url}/batch", headers=o["tech"], json={**b, "tested_at": "2020-01-01T00:00:00Z"}).status_code == 422
    assert client.post(f"{url}/batch", headers=o["tech"], json={**b, "tested_at": (NOW + dt.timedelta(days=1)).isoformat()}).status_code == 422
    assert client.post(f"{url}/batch", headers=o["customer"], json=b).status_code == 403
    rows = client.post(f"{url}/batch", headers=o["tech"], json=b).json()["items"]
    r = submit(client, o)
    assert [m["detail"] for m in r["missing"]] == ["CT-3 không đạt"]
    ct(client, o, "CT-3", True, at=NOW.isoformat())
    wrong = client.get(url, headers=o["tech"]).json()["items"][0]
    assert get(client, o, r["id"])["status"] == "queued"
    v = client.post(f"/v1/registry/conformance/{wrong['id']}/void", headers=o["tech"], json={"note": "ghi nhầm máy"})
    assert v.status_code == 200 and [m["rule"] for m in get(client, o, r["id"])["missing"]] == ["CONFORMANCE"]
    assert wrong["id"] not in {x["id"] for x in client.get(url, headers=o["tech"]).json()["items"]}
    assert wrong["id"] in {x["id"] for x in client.get(f"{url}?include_voided=true", headers=o["tech"]).json()["items"]}
    assert client.post(f"/v1/registry/conformance/{rows[0]['id']}/void", headers=o["customer"], json={"note": "xxx"}).status_code == 403


def test_ct_expiring_before_flight_is_explained(client, onboard):
    o = onboard(skip={"CT-4"})
    ct(client, o, "CT-4", True, at=(NOW - dt.timedelta(days=355)).isoformat())  # còn hạn 10 ngày
    m = submit(client, o, n=20)["missing"]
    assert len(m) == 1 and m[0]["detail"].startswith("CT-4 hết hạn") and "trước khi bay xong" in m[0]["detail"]


def test_self_declared_exemptions_are_shown_to_the_head(client, onboard):
    o = onboard(in_testing=False, mtow_kg=1.5)
    r = post(client, o, bvlos=False).json()
    assert len(board(client, o)[r["id"]]["exemptions"]) == 2


def test_temporary_number_stays_visible(client, onboard):
    o = onboard(skip={"device"})
    r = submit(client, o)
    client.post(f"/v1/registry/aircraft/{o['aircraft_id']}/verify-device", headers=o["staff"])
    x = get(client, o, r["id"])
    assert x["queue_no"].startswith("HL-") and x["temp_no"] == r["queue_no"]
    assert r["queue_no"] in notes(client, o, "queued")[0]["body"]


def test_drop_one_day_and_tell_whoever_lost_it(client, onboard):
    a, b = onboard(), onboard()
    rb = post(client, b, days=(21,)).json()
    ra = approve(client, a, post(client, a, days=(20, 21)).json()["id"]).json()
    assert approve(client, b, rb["id"]).json()["status"] == "not_scheduled"
    first, second = ra["items"]
    url = f"/v1/scheduling/requests/{ra['id']}/items"
    assert client.post(f"{url}/{second['id']}/cancel", headers=b["customer"]).status_code == 403
    x = client.post(f"{url}/{second['id']}/cancel", headers=a["customer"])
    assert x.status_code == 200 and x.json()["status"] == "scheduled"
    assert [i["status"] for i in x.json()["items"]] == ["scheduled", "cancelled"]
    n = notes(client, b, "slot_freed")
    assert len(n) == 1 and rb["queue_no"] in n[0]["title"] and f"{day(21)[8:]}/{day(21)[5:7]}/" in n[0]["title"]
    assert client.post(f"{url}/{second['id']}/cancel", headers=a["customer"]).status_code == 409
    assert client.post(f"{url}/{first['id']}/cancel", headers=a["customer"]).json()["status"] == "cancelled"
    assert client.get(f"/v1/scheduling/availability?start={day(20)}&end={day(20)}", headers=b["customer"]).json()["items"][0]["free_blocks"]


def test_read_all_notifications(client, onboard):
    o = onboard()
    submit(client, o)
    assert client.post("/v1/notifications/read-all", headers=o["customer"]).json()["read"] >= 1
    assert client.get("/v1/notifications?unread=true", headers=o["customer"]).json()["items"] == []


def test_status_is_in_vietnamese_in_errors(client, onboard):
    o = onboard()
    r = submit(client, o)
    url = f"/v1/scheduling/requests/{r['id']}/cancel"
    client.post(url, headers=o["customer"])
    x = client.post(url, headers=o["customer"])
    assert x.status_code == 409 and "đã huỷ" in x.text and "cancelled" not in x.text


def test_area_error_names_the_closest_permit(client, onboard):
    o = onboard()
    far = {"type": "Polygon", "coordinates": [[[105.0, 9.0], [105.1, 9.0], [105.1, 9.1], [105.0, 9.1], [105.0, 9.0]]]}
    for no, area, ceil in (("PB-XA", far, 120), ("PB-GAN", WIDE, 100)):
        d = new_doc(client, o, "flight_permit", number=no, scope={"area": area, "ceiling_m": ceil}).json()
        verify(client, o, d["id"])
    r = client.post("/v1/area/requests", json=area_body(o, ceiling=130), headers=o["customer"])
    assert r.status_code == 422 and "PB-GAN" in r.text and "PB-XA" not in r.text and "vùng ra ngoài" not in r.text


def test_second_aircraft_helper_still_eligible(client, onboard):
    o = onboard()
    assert submit(client, o, aircraft_id=second_aircraft(client, o))["status"] == "queued"
