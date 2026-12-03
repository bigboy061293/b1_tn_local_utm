"""AT-10 (Bảo mật) trên bản sao số: xác thực đa yếu tố chạy, nhật ký không sửa được. Xuất biên bản JSON và Markdown.

Tiêu chí AT-10 (Đặc tả Mục 9): có biên bản đánh giá; xác thực đa yếu tố chạy; nhật ký không sửa được. Biên bản đánh giá do
đơn vị độc lập lập (chuẩn bị ở `docs/security-assessment.md`); script này chạy hai phần B1 tự chứng minh được:

1. **MFA từng thao tác đặc quyền:** đọc mọi tuyến API của B1, lấy các tuyến đòi quyền đặc quyền (`PRIVILEGED`). Với mỗi
   tuyến, một vai trò có quyền đó gọi qua HTTP bằng token không có MFA: phải bị từ chối 403 và có bản ghi "denied" trong nhật
   ký; cùng vai trò có MFA thì không bị chặn vì MFA.
2. **MFA mọi truy cập từ xa:** B1 thứ hai chạy với `B1_REQUIRE_MFA_ALL=true` (bắt buộc khi vận hành): mọi vai trò không có
   MFA bị từ chối cả thao tác chỉ đọc.
3. **Nhật ký không sửa được:** B1 chạy bằng tài khoản CSDL riêng (không phải chủ sở hữu, `python -m b1.admin db-setup`):
   UPDATE, DELETE, TRUNCATE, tắt hoặc xoá trigger, đổi chủ sở hữu đều bị CSDL từ chối. Kẻ có quyền chủ sở hữu sửa một bản
   ghi: chuỗi mã băm chỉ đúng bản ghi đó. Ghi lại toàn bộ chuỗi cho khớp: mốc đầu chuỗi đã công bố trước đó phát hiện.

Chạy (PostgreSQL cục bộ, tài khoản quản trị tạo được CSDL và tài khoản):
    python tools/at10_twin.py --admin-url postgresql+psycopg://b1:b1@localhost:5432/postgres --out docs/acceptance/step8-at10
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import secrets
import socket
import subprocess
import sys
import time
import uuid

import httpx
import jwt
import sqlalchemy as sa

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi.routing import APIRoute  # noqa: E402

from b1.audit.service import GENESIS, AuditService, chain_hash  # noqa: E402
from b1.config import Settings  # noqa: E402
from b1.db import app_privilege_findings, grant_app_role, init_db, make_sessionmaker  # noqa: E402
from b1.identity.models import RoleAssignment, UserAccount  # noqa: E402
from b1.identity.roles import GRANTS, PRIVILEGED, Perm, Role  # noqa: E402
from tools.dev_token import AUDIENCE, DEV, ISSUER, KID, key  # noqa: E402

DB, ROLE = "b1_at10", "b1_app_at10"


def token(sub: str, mfa: bool) -> str:
    now = int(time.time())
    return jwt.encode({"iss": ISSUER, "aud": AUDIENCE, "sub": sub, "iat": now, "exp": now + 3600,
                       "amr": ["pwd", "otp"] if mfa else ["pwd"]}, key(), algorithm="RS256", headers={"kid": KID})


def hdr(role: Role, mfa: bool) -> dict:
    return {"Authorization": f"Bearer {token('at10-' + role.value, mfa)}"}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def route_perms(route: APIRoute) -> list[Perm]:
    """Quyền mà tuyến đòi qua `require(...)` (đọc từ closure của dependency)."""
    out: list[Perm] = []
    stack = list(route.dependant.dependencies)
    while stack:
        d = stack.pop()
        call = d.call
        if getattr(call, "__qualname__", "").startswith("require.") and call.__closure__:
            for cell in call.__closure__:
                v = cell.cell_contents
                if isinstance(v, tuple) and v and all(isinstance(x, Perm) for x in v):
                    out.extend(v)
        stack.extend(d.dependencies)
    return out


def api_routes(routes, prefix: str = ""):
    """(đường dẫn đầy đủ, APIRoute) của mọi tuyến, kể cả trong router được include (FastAPI ≥0.16x giữ router lồng)."""
    for r in routes:
        if isinstance(r, APIRoute):
            yield prefix + r.path, r
        elif hasattr(r, "original_router"):
            yield from api_routes(r.original_router.routes, prefix + getattr(r.include_context, "prefix", ""))


def fill_path(path: str) -> str:
    import re
    return re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)


def start_b1(app_url: str, port: int, mfa_all: bool, log: pathlib.Path) -> subprocess.Popen:
    env = {**os.environ, "B1_DATABASE_URL": app_url, "B1_DB_MANAGE_SCHEMA": "false", "B1_JWKS_FILE": str(DEV / "jwks.json"),
           "B1_OIDC_ISSUER": ISSUER, "B1_OIDC_AUDIENCE": AUDIENCE, "B1_REQUIRE_MFA_ALL": "true" if mfa_all else "false",
           "B1_MAVLINK_UDP_PORT": str(port)}  # hai bản B1 cùng máy: mỗi bản một cổng MAVLink
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "--factory", "b1.app:create_app", "--port", str(port),
                          "--log-level", "warning"], cwd=ROOT, env=env, stdout=log.open("w"), stderr=subprocess.STDOUT)
    for _ in range(100):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/healthz", timeout=1).status_code == 200:
                return p
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    p.kill()
    raise RuntimeError(f"B1 không lên ở cổng {port}, xem {log}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--admin-url", default="postgresql+psycopg://b1:b1@localhost:5432/postgres")
    ap.add_argument("--out", default="docs/acceptance/step8-at10")
    ap.add_argument("--logdir", default=os.environ.get("TMPDIR", "/tmp"))
    a = ap.parse_args()
    key()  # tạo khoá phát triển và .dev/jwks.json nếu chưa có
    started = dt.datetime.now(dt.timezone.utc)
    admin = sa.create_engine(a.admin_url, isolation_level="AUTOCOMMIT")
    pw = secrets.token_urlsafe(18)  # mật khẩu dùng một lần cho bản sao số, không ghi ra đâu
    with admin.connect() as c:
        c.exec_driver_sql(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)')
        c.exec_driver_sql(f'CREATE DATABASE "{DB}"')
        if c.execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": ROLE}).first():
            c.exec_driver_sql(f"ALTER ROLE {ROLE} LOGIN PASSWORD '{pw}'")
        else:
            c.exec_driver_sql(f"CREATE ROLE {ROLE} LOGIN PASSWORD '{pw}'")
    owner_url = sa.engine.make_url(a.admin_url).set(database=DB)
    app_url = owner_url.set(username=ROLE, password=pw).render_as_string(hide_password=False)
    owner = sa.create_engine(owner_url)

    # Chủ sở hữu tạo lược đồ và cấp quyền (python -m b1.admin db-setup), rồi cấp mỗi vai trò một tài khoản.
    init_db(owner)
    grants = grant_app_role(owner, ROLE)
    with make_sessionmaker(owner)() as s:
        for r in Role:
            u = UserAccount(issuer=ISSUER, subject=f"at10-{r.value}", display_name=f"AT-10 {r.value}")
            s.add(u)
            s.flush()
            s.add(RoleAssignment(user_id=u.id, role=r.value))
        s.commit()

    logdir = pathlib.Path(a.logdir)
    port_a, port_b = free_port(), free_port()
    procs = [start_b1(app_url, port_a, False, logdir / "at10-b1-a.log")]
    try:
        procs.append(start_b1(app_url, port_b, True, logdir / "at10-b1-b.log"))
    except RuntimeError:
        procs[0].kill()  # không để bản B1 thứ nhất chạy mồ côi giữ cổng
        raise
    result: dict = {"run": {"started": started.isoformat(timespec="seconds"), "db_role": ROLE, "grants": len(grants)}}
    try:
        # ---- 1. MFA từng thao tác đặc quyền ----
        from b1.app import create_app
        app = create_app(Settings(database_url=app_url, jwks_file=str(DEV / "jwks.json"), db_manage_schema=False),
                         create_schema=False)
        routes = []
        for full, rt in api_routes(app.routes):
            perms = route_perms(rt)
            priv = [p for p in perms if p in PRIVILEGED]
            if not priv:
                continue
            nonpriv = {p for p in perms if p not in PRIVILEGED}
            for method in sorted(rt.methods - {"HEAD", "OPTIONS"}):
                routes.append((method, full, perms, priv, nonpriv))
        app.state.engine.dispose()

        c = httpx.Client(base_url=f"http://127.0.0.1:{port_a}", timeout=30)
        sweep = []
        for method, path, perms, priv, nonpriv in routes:
            for perm in priv:
                holders = [r for r in GRANTS[perm] if not any(r in GRANTS[n] for n in nonpriv)]
                for role in sorted(holders, key=lambda r: r.value):
                    url = fill_path(path)
                    body = {} if method in ("POST", "PUT", "PATCH") else None
                    r0 = c.request(method, url, headers=hdr(role, False), json=body)
                    r1 = c.request(method, url, headers=hdr(role, True), json=body)
                    reason0 = r0.json().get("detail") if r0.headers.get("content-type", "").startswith("application/json") else None
                    reason1 = r1.json().get("detail") if r1.headers.get("content-type", "").startswith("application/json") else None
                    ok = (r0.status_code == 403 and isinstance(reason0, str) and "đa yếu tố" in reason0
                          and not (r1.status_code == 403 and isinstance(reason1, str) and "đa yếu tố" in reason1))
                    sweep.append({"method": method, "path": path, "perm": perm.value, "role": role.value,
                                  "no_mfa": r0.status_code, "no_mfa_reason": reason0, "mfa": r1.status_code, "ok": ok})
        with owner.connect() as cx:
            denied = cx.execute(sa.text("SELECT count(*) FROM audit.audit_log WHERE outcome = 'denied' AND "
                                        "detail->>'reason' LIKE '%đa yếu tố%'")).scalar()
        result["mfa_privileged"] = {
            "routes": len({(m, p) for m, p, *_ in routes}), "calls": len(sweep), "passed": sum(x["ok"] for x in sweep),
            "audit_denied": denied, "failures": [x for x in sweep if not x["ok"]], "items": sweep,
            "ok": bool(sweep) and all(x["ok"] for x in sweep) and denied >= len(sweep)}

        # ---- 2. MFA mọi truy cập từ xa ----
        cb = httpx.Client(base_url=f"http://127.0.0.1:{port_b}", timeout=30)
        remote = []
        for role in Role:
            r0 = cb.get("/v1/me", headers=hdr(role, False))
            r1 = cb.get("/v1/me", headers=hdr(role, True))
            remote.append({"role": role.value, "no_mfa": r0.status_code, "mfa": r1.status_code,
                           "ok": r0.status_code == 403 and r1.status_code == 200})
        result["mfa_all"] = {"items": remote, "ok": all(x["ok"] for x in remote)}

        # ---- 3. Nhật ký không sửa được ----
        appeng = sa.create_engine(app_url)
        attempts = []
        for name, stmt in (("UPDATE", "UPDATE audit.audit_log SET outcome = 'ok' WHERE outcome = 'denied'"),
                           ("DELETE", "DELETE FROM audit.audit_log"),
                           ("TRUNCATE", "TRUNCATE audit.audit_log"),
                           ("DISABLE TRIGGER", "ALTER TABLE audit.audit_log DISABLE TRIGGER audit_log_append_only"),
                           ("DROP TRIGGER", "DROP TRIGGER audit_log_append_only ON audit.audit_log"),
                           ("OWNER TO", f"ALTER TABLE audit.audit_log OWNER TO {ROLE}"),
                           ("DROP TABLE", "DROP TABLE audit.audit_log")):
            try:
                with appeng.begin() as cx:
                    cx.exec_driver_sql(stmt)
                attempts.append({"op": name, "rejected": False, "error": None})
            except sa.exc.DBAPIError as e:
                attempts.append({"op": name, "rejected": True, "error": str(e.orig).splitlines()[0]})
        priv_findings = app_privilege_findings(appeng)
        appeng.dispose()

        audit_owner = AuditService(make_sessionmaker(owner))
        anchor = httpx.get(f"http://127.0.0.1:{port_a}/v1/audit/anchor", headers=hdr(Role.AUDITOR, True)).json()
        before = audit_owner.verify_chain()
        target = max(1, anchor["seq"] // 2)
        with owner.begin() as cx:
            cx.exec_driver_sql("ALTER TABLE audit.audit_log DISABLE TRIGGER audit_log_append_only")
            cx.execute(sa.text("UPDATE audit.audit_log SET outcome = 'ok' WHERE seq = :s"), {"s": target})
        one = audit_owner.verify_chain()
        # Ghi lại toàn bộ chuỗi cho khớp với bản ghi đã sửa.
        from b1.audit.models import AuditLog
        with make_sessionmaker(owner)() as s:
            rows = s.scalars(sa.select(AuditLog).order_by(AuditLog.seq)).all()
        prev, fixed = GENESIS, []
        for r in rows:
            h = chain_hash(prev, r)
            fixed.append({"s": r.seq, "p": prev, "h": h})
            prev = h
        with owner.begin() as cx:
            cx.execute(sa.text("UPDATE audit.audit_log SET prev_hash = :p, hash = :h WHERE seq = :s"), fixed)
            cx.exec_driver_sql("ALTER TABLE audit.audit_log ENABLE TRIGGER audit_log_append_only")
        rewritten = audit_owner.verify_chain()
        anchored = httpx.get(f"http://127.0.0.1:{port_a}/v1/audit/verify", headers=hdr(Role.AUDITOR, True),
                             params={"anchor_seq": anchor["seq"], "anchor_hash": anchor["hash"]}).json()
        result["audit"] = {
            "app_role_attempts": attempts, "app_role_findings": priv_findings,
            "chain_before": before, "anchor": anchor, "tamper_one": {"seq": target, "verify": one},
            "rewrite_all": {"verify": rewritten, "verify_with_anchor": anchored},
            "ok": (all(x["rejected"] for x in attempts) and not priv_findings and before["ok"]
                   and one == {"ok": False, "records": target - 1, "first_bad_seq": target}
                   and rewritten["ok"] and not anchored["ok"] and anchored["anchor"]["match"] is False)}
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            p.wait(10)
        owner.dispose()
        with admin.connect() as cx:
            cx.exec_driver_sql(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)')
            cx.exec_driver_sql(f"ALTER ROLE {ROLE} NOLOGIN PASSWORD NULL")
        admin.dispose()

    result["run"]["finished"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    result["ok"] = all(result[k]["ok"] for k in ("mfa_privileged", "mfa_all", "audit"))
    out = ROOT / a.out
    out.with_suffix(".json").write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str))
    out.with_suffix(".md").write_text(render(result))
    print(json.dumps({k: result[k]["ok"] for k in ("mfa_privileged", "mfa_all", "audit")}, ensure_ascii=False))
    return 0 if result["ok"] else 1


def render(r: dict) -> str:
    m, ma, au = r["mfa_privileged"], r["mfa_all"], r["audit"]
    yes = lambda b: "**ĐẠT**" if b else "**KHÔNG ĐẠT**"  # noqa: E731
    by_perm: dict[str, set] = {}
    for x in m["items"]:
        by_perm.setdefault(x["perm"], set()).add(x["role"])
    unused = sorted({p.value for p in PRIVILEGED} - set(by_perm))
    lines = [
        "# AT-10 Bảo mật: chạy trên bản sao số",
        "",
        f"Chạy {r['run']['started']} → {r['run']['finished']} (UTC) bằng `tools/at10_twin.py`. Số liệu đầy đủ ở tệp .json cùng tên.",
        "",
        "## Kết quả",
        "",
        "| Tiêu chí (Đặc tả Mục 9) | Phép thử | Kết quả |",
        "|---|---|---|",
        f"| Xác thực đa yếu tố chạy | {m['routes']} tuyến API đặc quyền, {m['calls']} lần gọi (vai trò có quyền, không MFA): "
        f"{m['passed']}/{m['calls']} bị từ chối 403 và qua khi có MFA; {m['audit_denied']} bản ghi từ chối trong nhật ký | {yes(m['ok'])} |",
        f"| Xác thực đa yếu tố chạy | `B1_REQUIRE_MFA_ALL=true`: {sum(x['ok'] for x in ma['items'])}/{len(ma['items'])} vai trò "
        f"không MFA bị từ chối cả thao tác chỉ đọc, có MFA thì vào được | {yes(ma['ok'])} |",
        f"| Nhật ký không sửa được | Tài khoản CSDL của ứng dụng: {sum(x['rejected'] for x in au['app_role_attempts'])}/"
        f"{len(au['app_role_attempts'])} thao tác sửa, xoá, tắt trigger bị CSDL từ chối; chủ sở hữu sửa bản ghi "
        f"{au['tamper_one']['seq']}: chuỗi đứt đúng tại {au['tamper_one']['verify'].get('first_bad_seq')}; ghi lại toàn bộ "
        f"chuỗi: mốc đầu chuỗi đã công bố (seq {au['anchor']['seq']}) phát hiện | {yes(au['ok'])} |",
        "| Có biên bản đánh giá | Do đơn vị đánh giá độc lập lập. Hồ sơ chuẩn bị: `docs/security-assessment.md`, "
        "`step7-security.md` | **Chờ đơn vị đánh giá** |",
        "",
        "## 1. MFA từng thao tác đặc quyền",
        "",
        "B1 thứ nhất chạy như môi trường phát triển (`B1_REQUIRE_MFA_ALL=false`), để thấy riêng lớp kiểm MFA của từng quyền "
        "đặc quyền. Mỗi tuyến được gọi với đường dẫn ngẫu nhiên và thân rỗng: lần không MFA phải dừng ở 403 trước khi chạm dữ "
        "liệu; lần có MFA chỉ cần không bị chặn vì MFA (thường là 404 hoặc 422 vì dữ liệu giả).",
        "",
        "| Quyền đặc quyền | Vai trò đã thử |",
        "|---|---|",
        *[f"| `{p}` | {', '.join(sorted(v))} |" for p, v in sorted(by_perm.items())],
        "",
        *([f"Quyền đặc quyền chưa có tuyến API nào dùng: {', '.join(f'`{x}`' for x in unused)}.", ""] if unused else []),
    ]
    if m["failures"]:
        lines += ["Không đạt:", "", "| Tuyến | Quyền | Vai trò | Không MFA | Có MFA |", "|---|---|---|---|---|",
                  *[f"| {x['method']} {x['path']} | {x['perm']} | {x['role']} | {x['no_mfa']} | {x['mfa']} |" for x in m["failures"]], ""]
    lines += [
        "Ngoài `require(...)` ở tuyến, một số quyền đặc quyền được kiểm trong thân hàm bằng `has()` (cùng quy tắc MFA). "
        "Phần đó có kiểm thử đơn vị, không nằm trong lượt quét này.",
        "",
        "## 2. MFA mọi truy cập từ xa",
        "",
        "| Vai trò | Không MFA | Có MFA |",
        "|---|---|---|",
        *[f"| {x['role']} | {x['no_mfa']} | {x['mfa']} |" for x in ma["items"]],
        "",
        "Khi vận hành, `B1_DEPLOYMENT=production` từ chối khởi động nếu `B1_REQUIRE_MFA_ALL` chưa bật (bước 7d).",
        "",
        "## 3. Nhật ký không sửa được",
        "",
        f"Chủ sở hữu CSDL tạo lược đồ và cấp quyền (`python -m b1.admin db-setup --app-role {r['run']['db_role']}`). B1 chạy "
        "bằng tài khoản ứng dụng, chỉ được INSERT, SELECT trên `audit.audit_log`.",
        "",
        "| Thao tác bằng tài khoản ứng dụng | Bị từ chối | Lỗi CSDL |",
        "|---|---|---|",
        *[f"| {x['op']} | {'có' if x['rejected'] else '**không**'} | {x['error'] or ''} |" for x in au["app_role_attempts"]],
        "",
        f"Kiểm quyền lúc khởi động (`check_db`): {len(au['app_role_findings'])} mục nghiêm trọng. Nếu ứng dụng dùng tài khoản "
        "chủ sở hữu hoặc quản trị, `B1_DEPLOYMENT=production` từ chối khởi động.",
        "",
        "Kẻ chiếm được tài khoản chủ sở hữu CSDL:",
        "",
        f"- Sửa bản ghi {au['tamper_one']['seq']}: `verify_chain` báo đứt tại {au['tamper_one']['verify'].get('first_bad_seq')}.",
        f"- Tính lại mã băm cho cả chuỗi: chuỗi tự khớp (`ok={au['rewrite_all']['verify']['ok']}`), nhưng bản ghi "
        f"{au['anchor']['seq']} không còn mang mã băm đã công bố `{au['anchor']['hash'][:16]}…`: "
        f"`GET /v1/audit/verify?anchor_seq=…&anchor_hash=…` trả `ok={au['rewrite_all']['verify_with_anchor']['ok']}`.",
        "",
        "Vì vậy mốc đầu chuỗi (`GET /v1/audit/anchor`, `python -m b1.admin audit-anchor`) cần được công bố định kỳ ra ngoài B1: "
        "in vào báo cáo tháng (việc 8c) và gửi cơ quan quản lý.",
        "",
        "## Giới hạn",
        "",
        "- MFA được giả lập bằng claim `amr` trong token ký bằng khoá phát triển. Với bên cấp danh tính thật, cần bật OTP hoặc "
        "khoá phần cứng và kiểm `amr` trong token thật.",
        "- Biên bản đánh giá an ninh và kiểm thử xâm nhập (O6) do đơn vị độc lập làm trên hệ thống thật.",
        "",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
