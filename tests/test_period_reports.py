"""F-09: báo cáo tháng, báo cáo đột xuất: số liệu theo kỳ từ các dịch vụ, viết, ký, PDF niêm phong, mốc nhật ký truy vết."""
from __future__ import annotations

import datetime as dt
import hashlib

import jwt
import pytest
from sqlalchemy import text

from b1.identity.roles import Role
from b1.records.period import GROUPS, month_period
from tests.test_records import fly_and_land

VN = dt.timezone(dt.timedelta(hours=7))


@pytest.fixture
def dso(make_user):
    return make_user(Role.DUTY_SAFETY_OFFICER)[1]


def test_month_period_is_vietnam_time():
    s, e = month_period("2026-12")
    assert s == dt.datetime(2026, 11, 30, 17, 0, tzinfo=dt.timezone.utc)
    assert e == dt.datetime(2026, 12, 31, 17, 0, tzinfo=dt.timezone.utc)
    assert month_period("2026-11")[1] == s


def test_ad_hoc_report_counts_flight_and_signs(client, app, flying, dso, make_user):
    t0 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1)
    f = flying()
    fly_and_land(client, app, f, n=10)
    _, head = make_user(Role.CORRIDOR_HEAD)
    _, aud = make_user(Role.AUDITOR)
    _, cust = make_user(Role.CUSTOMER_OPERATOR)
    body = {"kind": "ad_hoc", "start": t0.isoformat(), "end": (t0 + dt.timedelta(hours=3)).isoformat(),
            "reason": "Ban công tác liên ngành yêu cầu số liệu ngày thử"}
    assert client.post("/v1/period-reports", headers=cust, json=body).status_code == 403
    assert client.post("/v1/period-reports", headers=head, json={**body, "reason": " "}).status_code == 400
    r = client.post("/v1/period-reports", headers=head, json=body)
    assert r.status_code == 201, r.text
    rep = r.json()
    assert rep["ref"].startswith("BCDX-") and rep["state"] == "draft"
    assert [g["key"] for g in rep["groups"]] == [k for k, _ in GROUPS]
    c = rep["content"]
    assert not [k for k, v in c.items() if "error" in v], c
    assert c["flights"]["flights"] >= 1 and c["flights"]["takeoff_clearances"] >= 1
    assert c["audit"]["chain_ok"] is True and len(c["audit"]["chain_head"]) == 64

    # Ký cần tóm tắt và MFA; người chỉ đọc xem được.
    assert client.post(f"/v1/period-reports/{rep['id']}/sign", headers=head, json={"confirm": True}).status_code == 409
    e = client.patch(f"/v1/period-reports/{rep['id']}", headers=head,
                     json={"summary": "Ngày thử bình thường.", "notes": {"alerts": "Không có cảnh báo nguy cấp."}}).json()
    assert e["text"]["notes"] == {"alerts": "Không có cảnh báo nguy cấp."}
    assert client.patch(f"/v1/period-reports/{rep['id']}", headers=head, json={"notes": {"khong-co": "x"}}).status_code == 400
    _, head_nomfa = make_user(Role.CORRIDOR_HEAD, mfa=False)
    assert client.post(f"/v1/period-reports/{rep['id']}/sign", headers=head_nomfa, json={"confirm": True}).status_code == 403
    s = client.post(f"/v1/period-reports/{rep['id']}/sign", headers=head, json={"confirm": True})
    assert s.status_code == 200, s.text
    signed = s.json()
    assert signed["state"] == "signed" and signed["pdf_sha256"]
    claims = jwt.decode(signed["signature"], options={"verify_signature": False})
    assert claims["typ"] == "b1.period-report" and claims["pdf_sha256"] == signed["pdf_sha256"]
    assert claims["audit_head"] == signed["content"]["audit"]["chain_head"]

    pdf = client.get(f"/v1/period-reports/{rep['id']}/pdf", headers=aud)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert hashlib.sha256(pdf.content).hexdigest() == signed["pdf_sha256"] == pdf.headers["x-report-sha256"]
    assert client.patch(f"/v1/period-reports/{rep['id']}", headers=head, json={"summary": "sửa"}).status_code == 409
    with app.state.engine.begin() as cx, pytest.raises(Exception, match="đã ký không sửa được"):
        cx.execute(text("UPDATE records.period_report SET reason = 'sửa' WHERE id = :i"), {"i": rep["id"]})

    # Mốc trong báo cáo đối chiếu được với nhật ký truy vết.
    with app.state.engine.connect() as cx:
        h = cx.execute(text("SELECT hash FROM audit.audit_log WHERE seq = :s"),
                       {"s": signed["content"]["audit"]["chain_records"]}).scalar()
    assert h == signed["content"]["audit"]["chain_head"]
    acts = [x["action"] for x in client.get("/v1/audit?action=records.period_report.sign", headers=aud).json()["items"]]
    assert acts == ["records.period_report.sign"]


def test_monthly_report_once_per_month_and_auto_draft(client, app, make_user):
    _, head = make_user(Role.CORRIDOR_HEAD)
    month = (dt.datetime.now(VN).replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")
    future = (dt.datetime.now(VN).replace(day=28) + dt.timedelta(days=10)).strftime("%Y-%m")
    assert client.post("/v1/period-reports", headers=head, json={"kind": "monthly", "month": future}).status_code == 400
    assert client.post("/v1/period-reports", headers=head, json={"kind": "monthly", "month": "2026-13"}).status_code == 422

    # Vòng kiểm tự lập nháp tháng trước; lập lại chỉ tính lại số liệu của cùng bản nháp.
    svc = app.state.period_reports
    svc._last_tick = dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    svc.tick()
    items = client.get("/v1/period-reports?kind=monthly", headers=head).json()["items"]
    mine = [x for x in items if x["ref"] == f"BCT-{month}"]
    assert len(mine) == 1 and mine[0]["created_by_label"] == "system"
    again = client.post("/v1/period-reports", headers=head, json={"kind": "monthly", "month": month})
    assert again.status_code == 201 and again.json()["id"] == mine[0]["id"]
    assert again.json()["computed_at"] >= mine[0]["computed_at"]
    s, e = month_period(month)
    assert again.json()["period_start"].startswith(s.strftime("%Y-%m-%dT%H:%M")) and e > s


def test_period_stats_respect_window(app):
    """Kỳ không có gì thì mọi nhóm bằng 0 (cửa sổ được áp đúng ở từng dịch vụ)."""
    old = dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc)
    c = app.state.period_reports.compute(old, old + dt.timedelta(days=1))
    assert c["flights"]["flights"] == 0 and c["scheduling"]["requests_received"] == 0 and c["airspace"]["activated"] == 0
    assert c["alerts"]["alerts"] == 0 and c["control"]["stop_orders"] == 0 and c["incidents"]["incidents"] == 0
    assert c["test_reports"]["test_reports"] == 0 and c["audit"]["events"] == 0 and c["alerts"]["ack_time"] == {"n": 0}
