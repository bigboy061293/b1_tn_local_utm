"""Lệnh quản trị. Tạo tài khoản quản trị đầu tiên (kỹ sư CNTT), có ghi nhật ký với tác nhân "system":

    python -m b1.admin bootstrap --issuer https://idp.b1.local/realms/b1 --subject <sub> --name "Họ tên"
    python -m b1.admin machine-account --issuer … --subject <sub tài khoản dịch vụ> --name "Trạm RIS-1" --role ris_station
    python -m b1.admin verify-audit
    python -m b1.admin security-check [--json]   # kiểm cấu hình an ninh (Mục 8.3); mã thoát 1 khi còn mục nghiêm trọng
    B1_ALLOW_TWIN_TOOLS=1 python -m b1.admin twin-flight --uas-id SIM… --block block-1 --start-in-min 10

`twin-flight` chỉ dùng trên bản sao số: tạo một chuyến đã xếp lịch bắt đầu sau vài phút (quy trình xếp lịch thật chỉ nhận
khung từ ngày mai), để chạy cho phép cất cánh và bay ngay. Không chạy được khi thiếu B1_ALLOW_TWIN_TOOLS=1.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import uuid

from sqlalchemy import select

from b1.audit.service import SYSTEM, AuditService
from b1.config import Settings
from b1.db import init_db, make_engine, make_sessionmaker
from b1.identity.models import RoleAssignment, UserAccount
from b1.identity.roles import Role


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bootstrap")
    b.add_argument("--issuer", required=True)
    b.add_argument("--subject", required=True)
    b.add_argument("--name", required=True)
    va = sub.add_parser("verify-audit")
    va.add_argument("--anchor", help="SEQ:HASH đã công bố trước đó (python -m b1.admin audit-anchor)")
    sub.add_parser("audit-anchor")
    ma = sub.add_parser("machine-account", help="tài khoản máy: trạm RIS, cổng tỉnh, thiết bị telemetry của khách")
    ma.add_argument("--issuer", required=True)
    ma.add_argument("--subject", required=True, help="sub của tài khoản dịch vụ ở bên cấp danh tính")
    ma.add_argument("--name", required=True)
    ma.add_argument("--role", required=True, choices=["ris_station", "province_portal", "customer_operator", "customer_training"])
    ma.add_argument("--org", help="mã tổ chức của khách (vai trò customer_*)")
    us = sub.add_parser("user", help="tài khoản người với vai trò bất kỳ (chạy lại được: thêm vai trò còn thiếu)")
    us.add_argument("--issuer", required=True)
    us.add_argument("--subject", required=True)
    us.add_argument("--name", required=True)
    us.add_argument("--role", action="append", required=True, choices=[r.value for r in Role])
    us.add_argument("--org-name", help="đơn vị; chưa có thì tạo")
    us.add_argument("--org-kind", choices=["corridor", "customer", "regulator", "auditor"], default="customer")
    us.add_argument("--customer-profile", choices=["operator", "training"],
                    help="tạo luôn hồ sơ khách hàng (registry) cho đơn vị khách, để thử nghiệm")
    ds = sub.add_parser("db-setup", help="chạy bằng tài khoản chủ sở hữu CSDL: tạo lược đồ, cấp quyền cho tài khoản ứng dụng")
    ds.add_argument("--app-role", required=True)
    sc = sub.add_parser("security-check")
    sc.add_argument("--json", action="store_true")
    sc.add_argument("--no-db", action="store_true", help="chỉ kiểm cấu hình, không kết nối CSDL")
    t = sub.add_parser("twin-flight")
    t.add_argument("--uas-id", required=True)
    t.add_argument("--customer-id")
    t.add_argument("--block", action="append", required=True)
    t.add_argument("--start-in-min", type=int, default=10)
    t.add_argument("--minutes", type=int, default=30)
    t.add_argument("--queue-no", default=None)
    a = ap.parse_args()
    if a.cmd == "security-check":
        from b1.security.posture import as_dicts, check

        settings = Settings()
        found = check(settings)
        if not a.no_db:
            from b1.security.posture import check_db

            found += check_db(make_engine(settings.database_url))
        if a.json:
            print(json.dumps(as_dicts(found), ensure_ascii=False, indent=2))
        else:
            for f in found:
                print(f"{'NGHIÊM TRỌNG' if f.level == 'critical' else 'cảnh báo':12} [{f.id}] {f.message}")
            print(f"{sum(f.level == 'critical' for f in found)} mục nghiêm trọng, {sum(f.level == 'warn' for f in found)} cảnh báo")
        return 1 if any(f.level == "critical" for f in found) else 0
    settings = Settings()
    engine = make_engine(settings.database_url)
    if a.cmd == "db-setup":
        from b1.db import grant_app_role

        init_db(engine)
        for st in grant_app_role(engine, a.app_role):
            print(st)
        print(f"xong: {a.app_role} đọc ghi dữ liệu, không sửa xoá được nhật ký truy vết; chạy lại sau mỗi lần nâng cấp lược đồ")
        return 0
    if settings.db_manage_schema:
        init_db(engine)
    sm = make_sessionmaker(engine)
    audit = AuditService(sm)
    if a.cmd == "twin-flight":
        if os.environ.get("B1_ALLOW_TWIN_TOOLS") != "1":
            print("chỉ dùng trên bản sao số: đặt B1_ALLOW_TWIN_TOOLS=1")
            return 2
        from b1.operations.service import OperationsService

        st = dt.datetime.now(dt.timezone.utc).replace(microsecond=0) + dt.timedelta(minutes=a.start_in_min)
        qn = a.queue_no or f"TWIN-{st:%Y%m%d}-{uuid.uuid4().int % 10_000:04d}"
        fid = OperationsService(sm).create_flight(request_ref=qn, uas_id=a.uas_id, customer_id=uuid.UUID(a.customer_id) if a.customer_id
                                                  else None, starts_at=st, ends_at=st + dt.timedelta(minutes=a.minutes),
                                                  block_ids=a.block, bvlos=True)
        audit.record(SYSTEM, "twin.flight.inject", target_type="flight", target_id=fid,
                     detail={"uas_id": a.uas_id, "blocks": a.block, "starts_at": st.isoformat(), "queue_no": qn})
        print(fid)
        return 0
    if a.cmd == "audit-anchor":
        print(json.dumps(audit.anchor(), ensure_ascii=False))
        return 0
    if a.cmd == "verify-audit":
        if a.anchor:
            seq, _, h = a.anchor.partition(":")
            r = audit.check_anchor(int(seq), h)
        else:
            r = audit.verify_chain()
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r["ok"] else 1
    if a.cmd == "user":
        return _user(a, sm, audit)
    role = Role(a.role) if a.cmd == "machine-account" else Role.IT_ENGINEER
    org = uuid.UUID(a.org) if a.cmd == "machine-account" and a.org else None
    if role in (Role.CUSTOMER_OPERATOR, Role.CUSTOMER_TRAINING) and org is None:
        print("vai trò của khách cần --org")
        return 2
    with sm() as s:
        if s.scalar(select(UserAccount).where(UserAccount.issuer == a.issuer, UserAccount.subject == a.subject)):
            print("tài khoản đã có")
            return 1
        u = UserAccount(issuer=a.issuer, subject=a.subject, display_name=a.name, org_id=org)
        s.add(u)
        s.flush()
        s.add(RoleAssignment(user_id=u.id, role=role.value))
        s.commit()
    audit.record(SYSTEM, "identity.bootstrap" if a.cmd == "bootstrap" else "identity.machine_account", target_type="user",
                 target_id=u.id, after={"subject": a.subject, "display_name": a.name, "roles": [role.value],
                                        "org_id": str(org) if org else None})
    print(u.id)
    return 0


def _user(a, sm, audit) -> int:
    from b1.identity.models import Organization
    from b1.registry.models import Customer

    roles = [Role(r) for r in a.role]
    if any(r in (Role.CUSTOMER_OPERATOR, Role.CUSTOMER_TRAINING) for r in roles) and not a.org_name:
        print("vai trò của khách cần --org-name")
        return 2
    with sm() as s:
        org = None
        if a.org_name:
            org = s.scalar(select(Organization).where(Organization.name == a.org_name))
            if org is None:
                org = Organization(name=a.org_name, kind=a.org_kind)
                s.add(org)
                s.flush()
            if a.customer_profile and not s.scalar(select(Customer).where(Customer.org_id == org.id)):
                s.add(Customer(org_id=org.id, name=a.org_name, kind=a.customer_profile))
        u = s.scalar(select(UserAccount).where(UserAccount.issuer == a.issuer, UserAccount.subject == a.subject))
        created = u is None
        if created:
            u = UserAccount(issuer=a.issuer, subject=a.subject, display_name=a.name, org_id=org.id if org else None)
            s.add(u)
            s.flush()
        have = {r.role for r in s.scalars(select(RoleAssignment).where(RoleAssignment.user_id == u.id, RoleAssignment.valid_to.is_(None)))}
        added = [r.value for r in roles if r.value not in have]
        s.add_all(RoleAssignment(user_id=u.id, role=r) for r in added)
        s.commit()
        uid, oid = u.id, (org.id if org else None)
    if created or added:
        audit.record(SYSTEM, "identity.user.create" if created else "identity.role.grant", target_type="user", target_id=uid,
                     after={"subject": a.subject, "display_name": a.name, "roles_added": added,
                            "org_id": str(oid) if oid else None})
    print(uid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
