"""Cổng khách hàng và thông báo: trang tĩnh, cấu hình OIDC, thông báo kết quả xếp lịch và nhắc việc."""
from __future__ import annotations

import datetime as dt

import pytest
import sqlalchemy as sa

from b1.audit.service import SYSTEM
from b1.scheduling.calendar import TZ
from b1.scheduling.service import ItemIn


@pytest.fixture(autouse=True)
def clean(app):
    with app.state.engine.begin() as c:
        c.execute(sa.text("TRUNCATE scheduling.request_item, scheduling.flight_request, scheduling.block_reason, "
                          "scheduling.scheduling_run, scheduling.param, scheduling.queue_counter, operations.flight, "
                          "notify.notification, notify.push_subscription"))


def test_portal_served(client):
    r = client.get("/portal/")
    assert r.status_code == 200 and "Cổng khách hàng" in r.text
    assert client.get("/portal/static/app.js").status_code == 200
    cfg = client.get("/portal/config.json").json()
    assert cfg["client_id"] == "b1-portal" and cfg["issuer"].startswith("https://idp.test")


def test_home_offers_role_choice_before_login(client):
    r = client.get("/")
    assert r.status_code == 200 and "content-security-policy" in r.headers
    assert 'href="/portal/?login=1"' in r.text and "Khách hàng" in r.text
    assert 'href="/ops/?login=1"' in r.text and "Người quản lý" in r.text
    assert "password" not in r.text   # mật khẩu chỉ nhập ở bên cấp danh tính
    assert 'class="disclaimers"' not in r.text   # Vu 2026-12-28: bỏ bốn tuyên bố cố định khỏi giao diện web


def kinds(client, o):
    return [n["kind"] for n in client.get("/v1/notifications", headers=o["customer"]).json()["items"]]


def test_notifications_follow_request(client, app, onboard):
    o = onboard(skip={"verify:test_permit"})
    d = str(dt.datetime.now(TZ).date() + dt.timedelta(days=10))
    body = {"aircraft_id": o["aircraft_id"], "pilot_id": o["pilot_id"], "block_ids": ["block-1"], "items": [{"day": d, "slot": 0}]}
    rid = client.post("/v1/scheduling/requests", json=body, headers=o["customer"]).json()["id"]
    assert kinds(client, o) == ["blocked_submit"]
    client.post(f"/v1/registry/documents/{o['docs']['test_permit']}/verify", json={"decision": "verified"}, headers=o["staff"])
    client.post(f"/v1/scheduling/requests/{rid}/recheck", headers=o["customer"])
    client.post("/v1/scheduling/runs", headers=o["staff"])
    assert kinds(client, o)[:2] == ["scheduled", "queued"]
    n = client.get("/v1/notifications?unread=true", headers=o["customer"]).json()["items"][0]
    assert client.post(f"/v1/notifications/{n['id']}/read", headers=o["customer"]).json()["read_at"]
    other = onboard()
    assert client.post(f"/v1/notifications/{n['id']}/read", headers=other["customer"]).status_code == 404
    assert client.get("/v1/notifications", headers=other["customer"]).json()["items"] == []


def test_reminders_t7_t3_t1_once_each(client, app, onboard):
    o = onboard()
    svc = app.state.scheduling
    day = dt.date(2027, 4, 20)
    svc.submit(SYSTEM, o["customer_id"], aircraft_id=o["aircraft_id"], pilot_id=o["pilot_id"], priority_group=3, bvlos=True,
               block_ids=["block-1"], items=[ItemIn(day, 1)], now=dt.datetime(2027, 4, 1, 9, tzinfo=TZ))
    for d in (1, 13, 14, 15, 17, 18, 19):  # chạy nhiều kỳ, kể cả nhiều kỳ trong cùng một mốc
        svc.run(SYSTEM, now=dt.datetime(2027, 4, d, 16, tzinfo=TZ))
        svc.run(SYSTEM, now=dt.datetime(2027, 4, d, 16, 30, tzinfo=TZ))
    ks = kinds(client, o)
    assert ks.count("reminder_t7") == 1 and ks.count("reminder_t3") == 1 and ks.count("reminder_t1") == 1
    assert ks.count("scheduled") == 1


def test_pwa_manifest_and_service_worker(client):
    for app_ in ("portal", "ops"):
        m = client.get(f"/{app_}/manifest.webmanifest").json()
        assert m["start_url"] == f"/{app_}/" and m["scope"] == f"/{app_}/" and m["display"] == "standalone"
        assert all(client.get(i["src"]).status_code == 200 for i in m["icons"])
        sw = client.get(f"/{app_}/sw.js")
        assert sw.status_code == 200 and "javascript" in sw.headers["content-type"] and "showNotification" in sw.text
    assert 'rel="manifest" href="/portal/manifest.webmanifest"' in client.get("/portal/").text
    assert 'rel="manifest" href="/ops/manifest.webmanifest"' in client.get("/ops/live").text


def _sub(n: int, scope: str) -> dict:
    return {"endpoint": f"https://push.example/{scope}/{n}", "keys": {"p256dh": "B" * 87, "auth": "a" * 22}, "scope": scope}


def test_push_customer_notifications_and_critical_alerts(client, app, onboard, make_user):
    from b1.identity.roles import Role
    from b1.monitoring import rules

    push = app.state.push
    cfg = client.get("/v1/push/config").json()
    assert cfg["enabled"] and len(cfg["public_key"]) == 87   # khoá công khai P-256 dạng điểm không nén, base64url
    sent = []
    push._send = lambda info, data, urgent: sent.append((info["endpoint"], data, urgent)) or 201
    o, other = onboard(), onboard()
    assert client.post("/v1/push/subscriptions", json=_sub(1, "portal"), headers=o["customer"]).status_code == 201
    assert client.post("/v1/push/subscriptions", json=_sub(2, "portal"), headers=other["customer"]).status_code == 201
    # cán bộ không nhận thông báo của Cổng; khách không có quyền xác nhận cảnh báo
    assert client.post("/v1/push/subscriptions", json=_sub(3, "portal"), headers=o["staff"]).status_code == 403
    _, duty = make_user(Role.DUTY_SAFETY_OFFICER)
    _, it = make_user(Role.IT_ENGINEER)
    assert client.post("/v1/push/subscriptions", json=_sub(4, "ops"), headers=duty).json()["alerts"] is True
    assert client.post("/v1/push/subscriptions", json=_sub(5, "ops"), headers=it).status_code == 403   # không xác nhận cảnh báo
    assert client.post("/v1/push/subscriptions", json={**_sub(6, "ops"), "endpoint": "http://x/1"}, headers=duty).status_code == 422

    app.state.notify.notify(o["customer_id"], "scheduled", "Đã xếp lịch", "Khung 1 ngày mai", dedup_key="push-test-1")
    app.state.notify.notify(o["customer_id"], "scheduled", "Đã xếp lịch", "Khung 1 ngày mai", dedup_key="push-test-1")  # trùng: không gửi lại
    push.drain()
    assert [e for e, _, _ in sent] == ["https://push.example/portal/1"]
    assert "Đã xếp lịch" in sent[0][1] and sent[0][2] is False

    sent.clear()
    mon = app.state.monitor
    mon._raise(mon.key(None, "PUSH_TEST", "x"), rules.Condition("PUSH_TEST", "critical", "Vượt trần thử", subject="x"), None, None, None)
    push.drain()
    assert [(e, u) for e, _, u in sent] == [("https://push.example/ops/4", True)]
    mon.resolve_condition(None, "PUSH_TEST", "x")

    # máy đã huỷ đăng ký ở dịch vụ đẩy (410) bị xoá; người dùng tự tắt được máy của mình
    push._send = lambda info, data, urgent: 410
    app.state.notify.notify(o["customer_id"], "scheduled", "x", "y", dedup_key="push-test-2")
    push.drain()
    with app.state.engine.begin() as c:
        left = [r[0] for r in c.execute(sa.text("select endpoint from notify.push_subscription order by endpoint"))]
    assert "https://push.example/portal/1" not in left and "https://push.example/portal/2" in left
    r = client.post("/v1/push/subscriptions/remove", json={"endpoint": "https://push.example/portal/2"}, headers=o["customer"])
    assert r.json()["removed"] is False   # không phải máy của mình
    assert client.post("/v1/push/subscriptions/remove", json={"endpoint": "https://push.example/portal/2"},
                       headers=other["customer"]).json()["removed"] is True
