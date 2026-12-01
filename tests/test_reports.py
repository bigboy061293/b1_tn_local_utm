"""F-10: báo cáo kết quả bay thử: nháp tự động từ gói, viết, ký, PDF niêm phong, hạn ký theo ngày làm việc."""
from __future__ import annotations

import datetime as dt
import hashlib
import uuid

import jwt
import pytest
from sqlalchemy import text

from b1.identity.roles import Role
from b1.records.reports import add_working_days
from tests.test_records import fly_and_land

KEYS = ["general", "objectives", "airspace", "flight", "conformance", "c2", "energy", "data_quality", "surveillance", "events", "limitations"]


@pytest.fixture
def dso(make_user):
    return make_user(Role.DUTY_SAFETY_OFFICER)[1]


def test_working_days():
    fri = dt.datetime(2026, 12, 4, 9, 30, tzinfo=dt.timezone(dt.timedelta(hours=7)))
    assert add_working_days(fri, 3).astimezone(fri.tzinfo) == dt.datetime(2026, 12, 9, 9, 30, tzinfo=fri.tzinfo)  # thứ Tư
    mon = dt.datetime(2026, 12, 7, 2, 0, tzinfo=dt.timezone.utc)
    assert add_working_days(mon, 2) == dt.datetime(2026, 12, 9, 2, 0, tzinfo=dt.timezone.utc)


def test_draft_edit_sign_pdf(client, app, flying, dso, make_user):
    f = flying()
    n = fly_and_land(client, app, f, n=30)
    rec = client.post(f"/v1/flights/{f['fid']}/records", headers=dso, json={"reason": "báo cáo"}).json()
    _, aud = make_user(Role.AUDITOR)
    items = client.get(f"/v1/reports?flight_id={f['fid']}", headers=aud).json()["items"]
    assert len(items) == 1 and items[0]["state"] == "draft" and items[0]["record_id"] == rec["id"]
    rid = items[0]["id"]
    r = client.get(f"/v1/reports/{rid}", headers=aud).json()
    assert [g["key"] for g in r["groups"]] == KEYS and len(KEYS) == 11
    assert 0 <= r["draft_after_landing_s"] < 3600
    landed = dt.datetime.fromisoformat(r["landed_at"].replace("Z", "+00:00"))
    assert dt.datetime.fromisoformat(r["due_at"].replace("Z", "+00:00")) == add_working_days(landed, 3)
    c = r["content"]
    assert c["general"]["record"]["sha256"] == rec["sha256"] and c["data_quality"]["samples"] == n
    assert c["conformance"]["share_in_normal_pct"] == 100.0 and c["flight"]["takeoff"] and c["flight"]["landing"]
    assert c["flight"]["distance_km"] > 0 and c["limitations"]["statements"]
    # Viết
    _, tech = make_user(Role.FLIGHT_TEST_TECHNICIAN)
    assert client.patch(f"/v1/reports/{rid}", headers=dso, json={"objectives": "x"}).status_code == 403
    assert client.patch(f"/v1/reports/{rid}", headers=tech, json={"notes": {"khong_co": "x"}}).status_code == 400
    _, head = make_user(Role.CORRIDOR_HEAD)
    assert client.post(f"/v1/reports/{rid}/sign", headers=head, json={"confirm": True}).status_code == 409  # chưa có mục tiêu, kết luận
    e = client.patch(f"/v1/reports/{rid}", headers=tech, json={"objectives": "Thử bay theo tuyến khối 1, 5 Hz",
                                                               "conclusion": "Bám tuyến, không sự cố", "notes": {"c2": "Không đo RSSI"}})
    assert e.status_code == 200 and e.json()["text"]["notes"] == {"c2": "Không đo RSSI"}
    # Ký
    assert client.post(f"/v1/reports/{rid}/sign", headers=tech, json={"confirm": True}).status_code == 403
    _, head_nomfa = make_user(Role.CORRIDOR_HEAD, mfa=False)
    assert client.post(f"/v1/reports/{rid}/sign", headers=head_nomfa, json={"confirm": True}).status_code in (401, 403)
    assert client.get(f"/v1/reports/{rid}/pdf", headers=aud).status_code == 409
    s = client.post(f"/v1/reports/{rid}/sign", headers=head, json={"confirm": True})
    assert s.status_code == 200, s.text
    signed = s.json()
    assert signed["state"] == "signed" and signed["signed_after_landing_s"] is not None and not signed["overdue"]
    pdf = client.get(f"/v1/reports/{rid}/pdf", headers=aud)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert hashlib.sha256(pdf.content).hexdigest() == signed["pdf_sha256"] == pdf.headers["x-report-sha256"]
    jwks = client.get("/v1/signing-keys").json()
    claims = jwt.decode(signed["signature"], jwt.PyJWK(jwks["keys"][0]).key, algorithms=["ES256"])
    assert claims["pdf_sha256"] == signed["pdf_sha256"] and claims["record_sha256"] == rec["sha256"]
    # Đã ký thì không sửa
    assert client.patch(f"/v1/reports/{rid}", headers=tech, json={"conclusion": "sửa"}).status_code == 409
    assert client.post(f"/v1/reports/{rid}/sign", headers=head, json={"confirm": True}).status_code == 409
    with app.state.engine.begin() as conn, pytest.raises(Exception, match="không sửa được"):
        conn.execute(text("UPDATE records.test_report SET state = 'draft' WHERE id = :i"), {"i": rid})
    # Đính chính: phiên bản mới
    v2 = client.post(f"/v1/flights/{f['fid']}/reports", headers=tech, json={})
    assert v2.status_code == 201 and v2.json()["version"] == 2 and v2.json()["state"] == "draft"
    log = [x["action"] for x in client.get(f"/v1/audit?target_id={rid}", headers=aud).json()["items"]]
    assert {"records.test_report.draft", "records.test_report.edit", "records.test_report.sign"} <= set(log)


def test_overdue_report_raises_alert(client, app, flying, dso, monkeypatch):
    f = flying()
    fly_and_land(client, app, f, n=3)
    client.post(f"/v1/flights/{f['fid']}/records", headers=dso, json={"reason": "quá hạn"})
    monkeypatch.setattr(app.state.settings, "report_due_working_days", 0)
    r = app.state.reports.draft(__import__("b1.audit.service", fromlist=["SYSTEM"]).SYSTEM, f["fid"])
    assert r["version"] == 2 and r["overdue"] in (True, False)
    app.state.reports._last_tick = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    app.state.reports.tick()
    alerts = app.state.monitor.alerts(flight_id=f["fid"], kind="TEST_REPORT_DUE")
    assert alerts and alerts[0]["severity"] in ("warning", "critical")
