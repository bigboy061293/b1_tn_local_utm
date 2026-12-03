"""Nhật ký truy vết (F-12): chỉ ghi thêm, nối chuỗi mã băm, phát hiện được sửa đổi."""
from __future__ import annotations

import pytest
import sqlalchemy as sa

from b1.audit.service import SYSTEM
from b1.identity.roles import Role


def test_chain_verifies_and_is_append_only(app):
    audit = app.state.audit
    for i in range(5):
        audit.record(SYSTEM, "test.event", target_type="t", target_id=i, after={"i": i, "chữ": "có dấu"})
    assert audit.verify_chain()["ok"] is True
    with pytest.raises(sa.exc.DBAPIError):
        with app.state.engine.begin() as c:
            c.execute(sa.text("UPDATE audit.audit_log SET outcome='ok' WHERE action='test.event'"))
    with pytest.raises(sa.exc.DBAPIError):
        with app.state.engine.begin() as c:
            c.execute(sa.text("DELETE FROM audit.audit_log WHERE action='test.event'"))
    with pytest.raises(sa.exc.DBAPIError):
        with app.state.engine.begin() as c:
            c.execute(sa.text("TRUNCATE audit.audit_log"))


def test_tampering_is_detected(pg_url, signing_key):
    """Kẻ có quyền quản trị CSDL tắt trigger để sửa: chuỗi đứt đúng tại bản ghi bị sửa."""
    from b1.app import create_app
    from b1.config import Settings

    # Dùng CSDL riêng để không làm hỏng chuỗi của các bài khác.
    admin = sa.create_engine(pg_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.exec_driver_sql('CREATE DATABASE "b1_tamper_test"') if not c.execute(
            sa.text("SELECT 1 FROM pg_database WHERE datname='b1_tamper_test'")).first() else None
    url = pg_url.rsplit("/", 1)[0] + "/b1_tamper_test"
    try:
        app = create_app(Settings(database_url=url, jwks_file=signing_key[1]))
        audit = app.state.audit
        rows = [audit.record(SYSTEM, "test.tamper", target_id=i, after={"v": i}) for i in range(4)]
        with app.state.engine.begin() as c:
            c.execute(sa.text("ALTER TABLE audit.audit_log DISABLE TRIGGER audit_log_append_only"))
            c.execute(sa.text("UPDATE audit.audit_log SET after = '{\"v\": 99}' WHERE seq = :s"), {"s": rows[2].seq})
            c.execute(sa.text("ALTER TABLE audit.audit_log ENABLE TRIGGER audit_log_append_only"))
        r = audit.verify_chain()
        assert r == {"ok": False, "records": rows[2].seq - 1, "first_bad_seq": rows[2].seq}
        app.state.engine.dispose()
    finally:
        with admin.connect() as c:
            c.exec_driver_sql('DROP DATABASE IF EXISTS "b1_tamper_test" WITH (FORCE)')
        admin.dispose()


def test_audit_api_permissions(client, make_user):
    _, auditor = make_user(Role.AUDITOR)
    _, customer = make_user(Role.CUSTOMER_OPERATOR)
    assert client.get("/v1/audit/verify", headers=auditor).json()["ok"] is True
    assert client.get("/v1/audit", headers=customer).status_code == 403
    items = client.get("/v1/audit?action=audit.read", headers=auditor).json()["items"]
    assert items and items[-1]["outcome"] == "denied"


def test_app_role_cannot_alter_audit_log_and_anchor_detects_rewrite(pg_url, signing_key):
    """AT-10 "nhật ký không sửa được": chủ sở hữu tạo lược đồ, ứng dụng chạy bằng tài khoản riêng chỉ INSERT, SELECT trên
    nhật ký, nên không sửa, xoá, cũng không tắt được trigger. Mốc đầu chuỗi đã công bố phát hiện cả khi chủ sở hữu ghi lại
    toàn bộ chuỗi cho khớp."""
    from b1.app import create_app
    from b1.audit.service import GENESIS, chain_hash
    from b1.config import Settings
    from b1.db import app_privilege_findings, grant_app_role, init_db
    from b1.security.posture import InsecureConfiguration

    admin = sa.create_engine(pg_url, isolation_level="AUTOCOMMIT")
    db, role, pw = "b1_role_test", "b1_app_test", "Rk-test-only-7f3a"
    with admin.connect() as c:
        c.exec_driver_sql(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
        c.exec_driver_sql(f'CREATE DATABASE "{db}"')
        if not c.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role}).first():
            c.exec_driver_sql(f"CREATE ROLE {role} LOGIN PASSWORD '{pw}'")
    owner_url = pg_url.rsplit("/", 1)[0] + f"/{db}"
    app_url = sa.engine.make_url(owner_url).set(username=role, password=pw).render_as_string(hide_password=False)
    owner = sa.create_engine(owner_url)
    try:
        init_db(owner)
        grant_app_role(owner, role)
        assert {i for i, _ in app_privilege_findings(owner)} >= {"db.owner.audit.audit_log"}

        app = create_app(Settings(database_url=app_url, jwks_file=signing_key[1], db_manage_schema=False))
        assert not [f for f in app.state.security_findings if f.id.startswith("db.")]
        audit = app.state.audit
        rows = [audit.record(SYSTEM, "test.role", target_id=i, after={"v": i}) for i in range(4)]
        for stmt in ("UPDATE audit.audit_log SET outcome = 'x'", "DELETE FROM audit.audit_log", "TRUNCATE audit.audit_log",
                     "ALTER TABLE audit.audit_log DISABLE TRIGGER audit_log_append_only",
                     "DROP TRIGGER audit_log_append_only ON audit.audit_log"):
            with pytest.raises(sa.exc.DBAPIError):
                with app.state.engine.begin() as c:
                    c.execute(sa.text(stmt))
        anchor = audit.anchor()
        assert anchor["seq"] == rows[-1].seq and audit.check_anchor(anchor["seq"], anchor["hash"])["ok"]

        # Chủ sở hữu (hoặc kẻ chiếm được tài khoản đó) ghi lại toàn bộ chuỗi: chuỗi tự khớp, nhưng mốc đã công bố thì không.
        with owner.begin() as c:
            c.exec_driver_sql("ALTER TABLE audit.audit_log DISABLE TRIGGER audit_log_append_only")
            c.execute(sa.text("UPDATE audit.audit_log SET after = '{\"v\": 99}' WHERE seq = :s"), {"s": rows[1].seq})
        from b1.audit.models import AuditLog
        with app.state.sessionmaker() as s:
            all_rows = s.scalars(sa.select(AuditLog).order_by(AuditLog.seq)).all()
        prev, fixed = GENESIS, []
        for r in all_rows:
            fixed.append((r.seq, prev, chain_hash(prev, r)))
            prev = fixed[-1][2]
        with owner.begin() as c:
            for seq, ph, h in fixed:
                c.execute(sa.text("UPDATE audit.audit_log SET prev_hash = :p, hash = :h WHERE seq = :s"), {"p": ph, "h": h, "s": seq})
            c.exec_driver_sql("ALTER TABLE audit.audit_log ENABLE TRIGGER audit_log_append_only")
        assert audit.verify_chain()["ok"] is True
        r = audit.check_anchor(anchor["seq"], anchor["hash"])
        assert r["ok"] is False and r["anchor"]["match"] is False
        app.state.engine.dispose()

        # Vận hành thật mà ứng dụng dùng tài khoản chủ sở hữu thì B1 từ chối khởi động.
        import pathlib

        from b1.security.posture import enforce
        from tests.test_security import hardened
        with pytest.raises(InsecureConfiguration, match=r"db\.owner\.audit\.audit_log"):
            enforce(hardened(pathlib.Path(signing_key[1]).parent), owner)
    finally:
        owner.dispose()
        with admin.connect() as c:
            c.exec_driver_sql(f'DROP DATABASE IF EXISTS "{db}" WITH (FORCE)')
        admin.dispose()
