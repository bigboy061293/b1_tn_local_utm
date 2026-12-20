"""Đăng ký tài khoản B1 (F-12): người đã có danh tính gửi yêu cầu, kỹ sư CNTT duyệt hoặc từ chối; không tự cấp vai trò."""
from __future__ import annotations

import datetime as dt
import uuid

import pytest

from b1.identity.roles import Role


def hdr(tok: str) -> dict:
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture
def it(make_user):
    return make_user(Role.IT_ENGINEER)[1]


@pytest.fixture
def org(client, it):
    def _make(kind: str) -> str:
        r = client.post("/v1/organizations", headers=it, json={"name": f"{kind}-{uuid.uuid4().hex[:6]}", "kind": kind})
        assert r.status_code == 201, r.text
        return r.json()["id"]
    return _make


def body(**over) -> dict:
    return {"display_name": "Nguyễn Văn A", "email": "a@example.vn", "phone": "+84 912 345 678",
            "requested_roles": ["duty_safety_officer"], "reason": "Trực ca an toàn bay tại hành lang", **over}


def test_register_approve_then_sign_in(client, app, make_token, it, org):
    sub = f"new-{uuid.uuid4().hex[:8]}"
    me = hdr(make_token(sub))
    assert client.get("/v1/me", headers=me).status_code == 403  # chưa có tài khoản
    corridor = org("corridor")
    r = client.post("/v1/registrations", headers=me, json=body(org_id=corridor))
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert r.json()["status"] == "pending" and "decided_by" not in r.json()
    # Gửi trùng khi còn chờ: từ chối
    assert client.post("/v1/registrations", headers=me, json=body()).status_code == 409
    # Vẫn chưa vào được, chưa tự có vai trò
    assert client.get("/v1/me", headers=me).status_code == 403
    pend = client.get("/v1/registrations?status=pending", headers=it).json()["items"]
    assert rid in [x["id"] for x in pend]

    # Kỹ sư CNTT cấp vai trò khác vai trò xin (ít quyền hơn)
    a = client.post(f"/v1/registrations/{rid}/approve", headers=it, json={"roles": ["flight_test_technician"], "note": "bắt đầu từ KTV"})
    assert a.status_code == 200, a.text
    assert a.json()["status"] == "approved" and a.json()["user_id"]
    who = client.get("/v1/me", headers=me).json()
    assert who["roles"] == ["flight_test_technician"] and who["display_name"] == "Nguyễn Văn A"
    assert client.post(f"/v1/registrations/{rid}/approve", headers=it, json={"roles": ["auditor"]}).status_code == 409
    assert client.post("/v1/registrations", headers=me, json=body()).status_code == 403  # đã có tài khoản
    users = client.get(f"/v1/users?org_id={corridor}", headers=it).json()["items"]
    assert [u["subject"] for u in users] == [sub]

    acts = [x.action for x in app.state.audit.list(target_id=rid)]
    assert {"identity.registration.submit", "identity.registration.approve"} <= set(acts)
    sub_log = app.state.audit.list(action="identity.registration.submit", target_id=rid)[0]
    assert "email" not in (sub_log.after or {}) and "phone" not in (sub_log.after or {})
    assert app.state.audit.list(action="identity.user.create", target_id=a.json()["user_id"])


def test_reject_and_withdraw(client, make_token, it):
    me = hdr(make_token(f"r-{uuid.uuid4().hex[:8]}"))
    rid = client.post("/v1/registrations", headers=me, json=body()).json()["id"]
    assert client.post(f"/v1/registrations/{rid}/reject", headers=it, json={"note": "x"}).status_code == 422  # cần lý do
    r = client.post(f"/v1/registrations/{rid}/reject", headers=it, json={"note": "Không thuộc biên chế hành lang"})
    assert r.json()["status"] == "rejected"
    mine = client.get("/v1/registrations/mine", headers=me).json()["items"]
    assert mine[0]["decision_note"] == "Không thuộc biên chế hành lang" and "decided_by" not in mine[0]
    # Gửi lại được sau khi bị từ chối, rồi tự rút
    rid2 = client.post("/v1/registrations", headers=me, json=body()).json()["id"]
    assert client.post(f"/v1/registrations/mine/{rid2}/withdraw", headers=me).json()["status"] == "withdrawn"
    assert client.post(f"/v1/registrations/{rid2}/approve", headers=it, json={"roles": ["auditor"]}).status_code == 409
    # Người khác không rút được yêu cầu của mình
    rid3 = client.post("/v1/registrations", headers=me, json=body()).json()["id"]
    other = hdr(make_token(f"o-{uuid.uuid4().hex[:8]}"))
    assert client.post(f"/v1/registrations/mine/{rid3}/withdraw", headers=other).status_code == 404


def test_customer_accounts_need_customer_org_and_expiry(client, make_token, it, org):
    cust, corridor = org("customer"), org("corridor")
    me = hdr(make_token(f"c-{uuid.uuid4().hex[:8]}"))
    rid = client.post("/v1/registrations", headers=me, json=body(requested_roles=["customer_operator"], org_id=cust)).json()["id"]
    exp = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=90)).isoformat()
    ap = lambda j: client.post(f"/v1/registrations/{rid}/approve", headers=it, json=j)  # noqa: E731
    assert ap({"roles": ["customer_operator"]}).status_code == 422                                     # thiếu hạn
    assert ap({"roles": ["customer_operator"], "expires_at": exp, "org_id": corridor}).status_code == 422  # sai loại đơn vị
    assert ap({"roles": ["customer_operator", "auditor"], "expires_at": exp}).status_code == 422       # trộn vai trò
    assert ap({"roles": ["auditor"]}).status_code == 422                                               # người của khách nhận vai trò nội bộ
    r = ap({"roles": ["customer_operator"], "expires_at": exp})
    assert r.status_code == 200, r.text
    assert client.get("/v1/me", headers=me).json()["roles"] == ["customer_operator"]


def test_guards(client, make_token, make_user, it):
    me = hdr(make_token(f"g-{uuid.uuid4().hex[:8]}"))
    # Không tự xin tài khoản máy
    assert client.post("/v1/registrations", headers=me, json=body(requested_roles=["ris_station"])).status_code == 422
    assert client.post("/v1/registrations", headers=me, json=body(org_id=str(uuid.uuid4()))).status_code == 422
    assert client.post("/v1/registrations", json=body()).status_code == 401
    rid = client.post("/v1/registrations", headers=me, json=body()).json()["id"]
    assert client.post(f"/v1/registrations/{rid}/approve", headers=it, json={"roles": ["province_portal"]}).status_code == 422
    # Chỉ kỹ sư CNTT có MFA mới xem, duyệt
    for role in (Role.CORRIDOR_HEAD, Role.AUDITOR, Role.CUSTOMER_OPERATOR):
        _, h = make_user(role)
        assert client.get("/v1/registrations", headers=h).status_code == 403
        assert client.post(f"/v1/registrations/{rid}/approve", headers=h, json={"roles": ["auditor"]}).status_code == 403
    _, it_nomfa = make_user(Role.IT_ENGINEER, mfa=False)
    assert client.post(f"/v1/registrations/{rid}/approve", headers=it_nomfa, json={"roles": ["auditor"]}).status_code == 403
    assert client.get(f"/v1/registrations/{rid}", headers=it).json()["status"] == "pending"


def test_request_cap_per_identity(client, make_token, it):
    me = hdr(make_token(f"cap-{uuid.uuid4().hex[:8]}"))
    from b1.identity.registration import MAX_REQUESTS_PER_IDENTITY
    for _ in range(MAX_REQUESTS_PER_IDENTITY):
        rid = client.post("/v1/registrations", headers=me, json=body()).json()["id"]
        client.post(f"/v1/registrations/mine/{rid}/withdraw", headers=me)
    assert client.post("/v1/registrations", headers=me, json=body()).status_code == 429


def test_pages_and_org_list(client, it, org, make_user):
    for path in ("/portal/register", "/ops/accounts", "/portal/static/register.js", "/portal/static/accounts.js", "/portal/static/roles.js"):
        assert client.get(path).status_code == 200, path
    oid = org("customer")
    items = client.get("/v1/organizations?kind=customer", headers=it).json()["items"]
    assert oid in [o["id"] for o in items] and all(o["kind"] == "customer" for o in items)
    name = next(o["name"] for o in items if o["id"] == oid)
    assert client.post("/v1/organizations", headers=it, json={"name": name, "kind": "customer"}).status_code == 409
    _, head = make_user(Role.CORRIDOR_HEAD)
    # Trưởng bộ phận đọc danh sách để lập hồ sơ khách hàng, nhưng không tạo đơn vị; khách hàng không đọc được
    assert client.get("/v1/organizations", headers=head).status_code == 200
    assert client.post("/v1/organizations", headers=head, json={"name": "X", "kind": "customer"}).status_code == 403
    _, cust = make_user(Role.CUSTOMER_OPERATOR)
    assert client.get("/v1/organizations", headers=cust).status_code == 403
