"""Kết nối CSDL. Mỗi dịch vụ có schema riêng; dịch vụ khác chỉ gọi qua API Python hoặc HTTP của nó (AT-13)."""
from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from b1.gate import POOL_CAPACITY

SCHEMAS = ("identity", "audit", "registry", "scheduling", "operations", "notify", "gateway", "airspace", "telemetry", "surveillance",
           "monitoring", "control", "incident", "records", "netrid", "uss", "rid", "area")

# Cột thêm sau khi bảng đã có dữ liệu (create_all không thêm cột vào bảng sẵn có). Chạy lại vô hại.
UPGRADE_SQL = """
ALTER TABLE airspace.block ADD COLUMN IF NOT EXISTS kind varchar(10) NOT NULL DEFAULT 'corridor';
ALTER TABLE airspace.block ADD COLUMN IF NOT EXISTS valid_from timestamptz;
ALTER TABLE airspace.block ADD COLUMN IF NOT EXISTS valid_to timestamptz;
ALTER TABLE scheduling.flight_request ADD COLUMN IF NOT EXISTS kind varchar(10) NOT NULL DEFAULT 'corridor';
ALTER TABLE registry.document ADD COLUMN IF NOT EXISTS scope jsonb;
ALTER TABLE registry.customer ADD COLUMN IF NOT EXISTS status_note varchar(300);
ALTER TABLE registry.aircraft ADD COLUMN IF NOT EXISTS retired boolean NOT NULL DEFAULT false;
ALTER TABLE registry.conformance_result ADD COLUMN IF NOT EXISTS voided_at timestamptz;
ALTER TABLE registry.conformance_result ADD COLUMN IF NOT EXISTS void_note varchar(300);
ALTER TABLE scheduling.flight_request ADD COLUMN IF NOT EXISTS temp_no varchar(40);
ALTER TABLE scheduling.flight_request ADD COLUMN IF NOT EXISTS priority_basis varchar(300);
ALTER TABLE scheduling.flight_request ADD COLUMN IF NOT EXISTS priority_confirmed boolean NOT NULL DEFAULT false;
"""


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> Engine:
    # Sức chứa đi cùng giới hạn yêu cầu cùng lúc ở b1/gate.py; kết nối ngoài 10 cái đầu đóng lại khi rảnh. PostgreSQL mặc định nhận 100.
    return create_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=POOL_CAPACITY - 10)


def make_sessionmaker(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


AUDIT_GUARD_SQL = """
CREATE OR REPLACE FUNCTION audit.forbid_change() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'audit.audit_log chỉ được ghi thêm (%%)', TG_OP;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS audit_log_append_only ON audit.audit_log;
CREATE TRIGGER audit_log_append_only BEFORE UPDATE OR DELETE ON audit.audit_log
  FOR EACH ROW EXECUTE FUNCTION audit.forbid_change();
DROP TRIGGER IF EXISTS audit_log_no_truncate ON audit.audit_log;
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit.audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION audit.forbid_change();
"""


def init_db(engine: Engine) -> None:
    """Tạo schema và bảng. Khi lược đồ ổn định sẽ chuyển sang migration (Alembic)."""
    from b1.audit import models as _a  # noqa: F401  đăng ký bảng vào Base.metadata
    from b1.identity import models as _i  # noqa: F401
    from b1.operations import models as _o  # noqa: F401
    from b1.registry import models as _r  # noqa: F401
    from b1.scheduling import models as _s  # noqa: F401
    from b1.notify import models as _n  # noqa: F401
    from b1.gateway import models as _g  # noqa: F401
    from b1.airspace import models as _sp  # noqa: F401
    from b1.monitoring import models as _m  # noqa: F401
    from b1.surveillance import models as _sv  # noqa: F401
    from b1.telemetry import models as _t  # noqa: F401
    from b1.control import models as _c  # noqa: F401
    from b1.incidents import models as _inc  # noqa: F401
    from b1.records import models as _rec
    from b1.netrid import models as _nr  # noqa: F401
    from b1.uss import models as _uss  # noqa: F401
    from b1.rid import models as _rid  # noqa: F401
    from b1.area import models as _area  # noqa: F401

    with engine.begin() as c:
        for s in SCHEMAS:
            c.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{s}"'))
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        c.exec_driver_sql(UPGRADE_SQL)
        c.exec_driver_sql(AUDIT_GUARD_SQL)
        c.exec_driver_sql(_rec.GUARD_SQL)


# Tài khoản CSDL của ứng dụng không phải chủ sở hữu bảng (AT-10, identity-and-audit.md "Vận hành"): chủ sở hữu tạo lược đồ
# và trigger, ứng dụng chỉ được đọc ghi dữ liệu. Nhờ vậy ứng dụng (hoặc kẻ chiếm được tài khoản của nó) không tắt được
# trigger chỉ-ghi-thêm và không sửa, xoá được nhật ký truy vết.
APP_REVOKES = (
    ("audit.audit_log", "UPDATE, DELETE, TRUNCATE"),
    ("records.flight_record", "UPDATE, TRUNCATE"),
)


def grant_app_role(engine: Engine, role: str) -> list[str]:
    """Cấp quyền cho tài khoản ứng dụng `role` trên mọi lược đồ B1. Chạy bằng tài khoản chủ sở hữu, sau `init_db`, và chạy
    lại sau mỗi lần nâng cấp lược đồ. Trả về các câu lệnh đã chạy."""
    if not role.replace("_", "").isalnum():
        raise ValueError(f"tên tài khoản không hợp lệ: {role!r}")
    q = f'"{role}"'
    stmts = []
    for sch in SCHEMAS:
        stmts += [f'GRANT USAGE ON SCHEMA "{sch}" TO {q}',
                  f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA "{sch}" TO {q}',
                  f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA "{sch}" TO {q}']
    stmts += [f"REVOKE {privs} ON {table} FROM {q}" for table, privs in APP_REVOKES]
    with engine.begin() as c:
        for st in stmts:
            c.exec_driver_sql(st)
    return stmts


def app_privilege_findings(engine: Engine) -> list[tuple[str, str]]:
    """(mã, mô tả) các điểm làm nhật ký truy vết sửa được bằng chính tài khoản CSDL của ứng dụng."""
    out = []
    with engine.connect() as c:
        su = c.execute(text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")).scalar()
        if su:
            out.append(("db.superuser", "ứng dụng kết nối CSDL bằng tài khoản quản trị (superuser)"))
        for table, privs in APP_REVOKES:
            sch, name = table.split(".")
            owner = c.execute(text("SELECT tableowner FROM pg_tables WHERE schemaname = :s AND tablename = :t"),
                              {"s": sch, "t": name}).scalar()
            if owner is None:
                continue
            if owner == c.execute(text("SELECT current_user")).scalar():
                out.append((f"db.owner.{table}", f"ứng dụng là chủ sở hữu {table}: tắt được trigger chỉ-ghi-thêm"))
                continue
            for priv in (x.strip() for x in privs.split(",")):
                if c.execute(text("SELECT has_table_privilege(current_user, :t, :p)"), {"t": table, "p": priv}).scalar():
                    out.append((f"db.priv.{table}.{priv.lower()}", f"ứng dụng có quyền {priv} trên {table}"))
    return out


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.sessionmaker() as s:
        yield s
