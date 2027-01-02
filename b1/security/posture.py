"""Kiểm cấu hình an ninh của B1 trước khi vận hành (Mục 8.3, bước 7).

Mỗi mục có mức:
- `critical`: không được vận hành thật. Với `B1_DEPLOYMENT=production`, B1 từ chối khởi động.
- `warn`: cần người có thẩm quyền xem và ghi lý do nếu chấp nhận.

Chạy tay: `python -m b1.admin security-check` (mã thoát 1 khi còn mục nghiêm trọng). Chỉ kiểm phần B1 tự biết; hạ tầng
(VLAN, mã hoá đĩa, cổng vào TLS) nằm trong `docs/security-assessment.md`.
"""
from __future__ import annotations

import os
import pathlib
import stat
import urllib.parse
from dataclasses import asdict, dataclass

from sqlalchemy.engine import make_url

from b1.config import Settings

DEV_DB_PASSWORDS = {"b1", "postgres", "password", "admin", ""}


@dataclass(frozen=True)
class Finding:
    id: str
    level: str  # critical | warn
    message: str


class InsecureConfiguration(RuntimeError):
    pass


def check(s: Settings) -> list[Finding]:
    out: list[Finding] = []

    def add(id_: str, level: str, msg: str) -> None:
        out.append(Finding(id_, level, msg))

    # Danh tính, xác thực
    if not s.require_mfa_all:
        add("auth.mfa", "critical", "B1_REQUIRE_MFA_ALL chưa bật: mọi truy cập từ xa phải có xác thực đa yếu tố (Mục 1.1)")
    elif "pwd" in s.mfa_amr_values:
        add("auth.mfa_pwd", "warn", "B1_MFA_AMR_VALUES coi mật khẩu (pwd) là đủ: MFA đang tạm tắt, bật lại trước khi vận hành thật")
    if s.ui_persist_session:
        add("auth.ui_persist_session", "warn", "B1_UI_PERSIST_SESSION bật: trang web giữ phiên qua lúc đóng trình duyệt, chỉ dùng khi thử nghiệm")
    if s.jwks_file:
        add("auth.jwks_file", "critical", "khoá công khai bên cấp danh tính đọc từ tệp cục bộ (B1_JWKS_FILE): dùng B1_JWKS_URL")
    elif not s.jwks_url:
        add("auth.jwks", "critical", "chưa cấu hình B1_JWKS_URL: không kiểm được token")
    for name, url in (("oidc_issuer", s.oidc_issuer), ("jwks_url", s.jwks_url)):
        if url and urllib.parse.urlparse(url).scheme != "https":
            add(f"auth.{name}.tls", "critical", f"{name} không dùng HTTPS: {url}")
    if not s.telemetry_require_scope:
        add("auth.telemetry_scope", "critical", "B1_TELEMETRY_REQUIRE_SCOPE tắt: token không có telemetry:write vẫn gửi được")

    # Khoá ký
    key = pathlib.Path(s.signing_key_file)
    if not key.exists():
        add("keys.signing.missing", "critical", f"không có khoá ký {key}: lấy từ hệ thống quản lý khoá (L9), B1 không tự tạo khi vận hành")
    else:
        mode = key.stat().st_mode
        if mode & (stat.S_IRWXG | stat.S_IRWXO):
            add("keys.signing.mode", "critical", f"khoá ký {key} đọc được bởi nhóm hoặc người khác (quyền {oct(mode & 0o777)}): đặt 600")
    if ".dev" in key.parts:
        add("keys.signing.dev_path", "warn", f"khoá ký nằm ở thư mục phát triển {key}")

    # CSDL
    try:
        u = make_url(s.database_url)
        if (u.password or "") in DEV_DB_PASSWORDS:
            add("db.password", "critical", "mật khẩu CSDL là mật khẩu mặc định của môi trường phát triển")
        host = u.host or ""
        local = host in ("", "localhost", "127.0.0.1", "::1") or host.startswith("/")
        sslmode = str(u.query.get("sslmode", ""))
        if not local and sslmode not in ("require", "verify-ca", "verify-full"):
            add("db.tls", "warn", f"kết nối CSDL tới {host} không bắt buộc TLS (sslmode={sslmode or 'mặc định'}): đặt sslmode=verify-full "
                "hoặc chứng minh đường IPsec trong vùng mạng vận hành")
    except Exception:  # noqa: BLE001
        add("db.url", "critical", "B1_DATABASE_URL không đọc được")

    # Kênh telemetry
    if s.mqtt_url:
        scheme = urllib.parse.urlparse(s.mqtt_url).scheme
        if scheme != "mqtts":
            add("mqtt.tls", "critical", "kênh MQTT không dùng TLS (cần mqtts://, TLS 1.3)")
        elif not s.mqtt_ca_file:
            add("mqtt.ca", "warn", "MQTT dùng kho CA của hệ thống: nên chỉ định CA của hành lang (B1_MQTT_CA_FILE)")
    if s.mavlink_udp_port:
        add("mavlink.zone", "warn", "kênh MAVLink UDP không mã hoá: chỉ mở trong vùng mạng trung gian nhận telemetry, "
            "đường từ khách tới đó phải qua IPsec hoặc mạng riêng (Mục 8.3)")
    if not s.trusted_proxies:
        add("ingress.trusted", "warn", "B1_TRUSTED_PROXIES rỗng: B1 không nhận được kết quả TLS của cổng vào (CT-6)")

    # Kết nối ngoài, dữ liệu
    if s.i02_connector == "mock":
        add("i02.mock", "critical", "I-02 đang dùng dữ liệu giả lập (B1_I02_CONNECTOR=mock)")
    if not s.metrics_token:
        add("metrics.token", "warn", "chưa đặt B1_METRICS_TOKEN: /metrics chỉ đọc được từ máy cục bộ")
    if ".dev" in pathlib.Path(s.records_dir).parts:
        add("records.dev_path", "warn", f"kho gói hồ sơ nằm ở thư mục phát triển {s.records_dir}")
    if not s.backup_status_file:
        add("backup.status", "warn", "chưa đặt B1_BACKUP_STATUS_FILE: B1 không theo dõi được sao lưu (Mục 8.2)")
    if s.uss_enabled:
        if s.uss_auth_kind == "dummy":
            add("uss.dummy_auth", "critical", "USS dùng máy chủ token thử (B1_USS_AUTH_KIND=dummy): dùng oauth2 của hệ sinh thái UTM")
        if not (s.uss_jwks_url or s.uss_public_key_file):
            add("uss.verify", "warn", "chưa có khoá kiểm token hệ sinh thái (B1_USS_JWKS_URL): API USS cho USS khác đang tắt")
        for name, url in (("dss_url", s.dss_url), ("uss_base_url", s.uss_base_url), ("uss_token_url", s.uss_token_url),
                          ("uss_jwks_url", s.uss_jwks_url)):
            if url and urllib.parse.urlparse(url).scheme != "https":
                add(f"uss.{name}.tls", "critical", f"{name} không dùng HTTPS: {url}")
    if s.uss_test_interface:
        add("uss.test_interface", "critical", "giao diện kiểm thử InterUSS đang bật (B1_USS_TEST_INTERFACE): chỉ dùng trong môi trường thử")
    if os.environ.get("B1_ALLOW_TWIN_TOOLS") == "1":
        add("twin.tools", "critical", "B1_ALLOW_TWIN_TOOLS=1: công cụ bản sao số đang bật")
    return out


def check_db(engine) -> list[Finding]:
    """Quyền của tài khoản CSDL ứng dụng trên nhật ký truy vết (AT-10: nhật ký không sửa được)."""
    from b1.db import app_privilege_findings

    try:
        found = app_privilege_findings(engine)
    except Exception as e:  # noqa: BLE001
        return [Finding("db.privileges.unknown", "warn", f"không kiểm được quyền CSDL của ứng dụng: {type(e).__name__}")]
    hint = " Chủ sở hữu chạy `python -m b1.admin db-setup --app-role <tài khoản ứng dụng>`, ứng dụng đặt B1_DB_MANAGE_SCHEMA=false."
    return [Finding(i, "critical", m + "." + hint) for i, m in found]


def enforce(s: Settings, engine=None) -> list[Finding]:
    """Gọi khi khởi động. Vận hành thật mà còn mục nghiêm trọng thì dừng; môi trường phát triển chỉ trả danh sách.
    Không có `engine`: chỉ kiểm cấu hình, chưa chạm CSDL. Có `engine`: chỉ kiểm quyền CSDL (gọi sau khi đã kiểm cấu hình)."""
    found = check(s) if engine is None else check_db(engine)
    if s.deployment == "production":
        crit = [f for f in found if f.level == "critical"]
        if crit:
            raise InsecureConfiguration("B1 không khởi động: cấu hình chưa an toàn để vận hành:\n" +
                                        "\n".join(f"- [{f.id}] {f.message}" for f in crit))
    return found


def as_dicts(found: list[Finding]) -> list[dict]:
    return [asdict(f) for f in found]
