"""Bước 7, an ninh thông tin (Mục 8.3): kiểm cấu hình khi vận hành, tiêu đề an ninh, tiêu đề TLS chỉ tin từ cổng vào."""
from __future__ import annotations

import os
import ssl

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from b1.config import Settings
from b1.security.headers import SecurityHeaders
from b1.security.posture import InsecureConfiguration, check, enforce
from b1.signing import Signer


def hardened(tmp_path, **kw) -> Settings:
    key = tmp_path / "b1.pem"
    if not key.exists():
        Signer(str(key))
    base = dict(deployment="production", require_mfa_all=True, oidc_issuer="https://idp.tayninh.gov.vn/realms/b1",
                jwks_url="https://idp.tayninh.gov.vn/realms/b1/protocol/openid-connect/certs",
                database_url="postgresql+psycopg://b1:Zq9-long-random@db.ops.b1:5432/b1?sslmode=verify-full",
                signing_key_file=str(key), i02_connector="manual", mqtt_url="mqtts://mq.dmz.b1:8883",
                mqtt_ca_file="/etc/b1/corridor-ca.pem", metrics_token="t", records_dir="/srv/b1/records",
                backup_status_file="/var/lib/b1-backup/status.json")
    base.update(kw)
    return Settings(**base)


def ids(found, level=None):
    return {f.id for f in found if level is None or f.level == level}


def test_hardened_configuration_has_no_findings(tmp_path, monkeypatch):
    monkeypatch.delenv("B1_ALLOW_TWIN_TOOLS", raising=False)
    s = hardened(tmp_path)
    assert check(s) == []
    assert enforce(s) == []


@pytest.mark.parametrize("override,finding", [
    ({"require_mfa_all": False}, "auth.mfa"),
    ({"jwks_url": None, "jwks_file": "/tmp/jwks.json"}, "auth.jwks_file"),
    ({"oidc_issuer": "http://idp.local/realms/b1"}, "auth.oidc_issuer.tls"),
    ({"telemetry_require_scope": False}, "auth.telemetry_scope"),
    ({"database_url": "postgresql+psycopg://b1:b1@db:5432/b1"}, "db.password"),
    ({"mqtt_url": "mqtt://mq:1883"}, "mqtt.tls"),
    ({"i02_connector": "mock"}, "i02.mock"),
])
def test_production_refuses_to_start_with_critical_finding(tmp_path, override, finding):
    s = hardened(tmp_path, **override)
    assert finding in ids(check(s), "critical")
    with pytest.raises(InsecureConfiguration, match=finding.replace(".", r"\.")):
        enforce(s)
    # môi trường phát triển chỉ báo, không dừng
    assert finding in ids(enforce(s.model_copy(update={"deployment": "dev"})))


def test_signing_key_must_exist_and_be_private(tmp_path):
    s = hardened(tmp_path, signing_key_file=str(tmp_path / "chua-co.pem"))
    assert "keys.signing.missing" in ids(check(s), "critical")
    with pytest.raises(FileNotFoundError):
        Signer(s.signing_key_file, create=False)
    assert not (tmp_path / "chua-co.pem").exists()
    s = hardened(tmp_path)
    os.chmod(s.signing_key_file, 0o644)
    assert "keys.signing.mode" in ids(check(s), "critical")


def test_warnings_for_infrastructure_dependent_items(tmp_path, monkeypatch):
    s = hardened(tmp_path, database_url="postgresql+psycopg://b1:Zq9-long-random@db.ops.b1:5432/b1", mavlink_udp_port=14560,
                 metrics_token=None)
    assert ids(check(s), "warn") == {"db.tls", "mavlink.zone", "metrics.token"}
    monkeypatch.setenv("B1_ALLOW_TWIN_TOOLS", "1")
    assert "twin.tools" in ids(check(s), "critical")


def test_create_app_stops_before_touching_anything(tmp_path):
    from b1.app import create_app

    with pytest.raises(InsecureConfiguration):
        create_app(hardened(tmp_path, require_mfa_all=False, database_url="postgresql+psycopg://b1:x@127.0.0.1:1/none"))


def test_security_headers(client, app):
    r = client.get("/healthz")
    h = r.headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY" and h["referrer-policy"] == "no-referrer"
    assert h["cache-control"] == "no-store"
    csp = h["content-security-policy"]
    assert "script-src 'self';" in csp and "frame-ancestors 'none'" in csp and "connect-src 'self' https://idp.test" in csp
    assert "strict-transport-security" not in h  # môi trường phát triển
    s = client.get("/portal/static/app.js").headers
    assert "content-security-policy" in s and s.get("cache-control") != "no-store"
    assert "content-security-policy" not in client.get("/docs").headers


def test_hsts_in_production():
    inner = FastAPI()
    inner.get("/x")(lambda: {"ok": True})
    prod = SecurityHeaders(inner, Settings(deployment="production", oidc_issuer="https://idp.tayninh.gov.vn/realms/b1"))
    h = TestClient(prod).get("/x").headers
    assert h["strict-transport-security"].startswith("max-age=31536000")
    assert "connect-src 'self' https://idp.tayninh.gov.vn;" in h["content-security-policy"]


def test_tls_headers_only_trusted_from_ingress(app):
    from b1.telemetry.api import tls_info

    forged = [(b"x-b1-tls-version", b"TLSv1.3"), (b"x-b1-client-verify", b"SUCCESS"), (b"x-b1-client-subject", b"CN=gia")]

    def req(host):
        return Request({"type": "http", "method": "POST", "path": "/", "headers": forged, "client": (host, 5000), "app": app})
    assert tls_info(req("203.0.113.7")) == {"tls_version": None, "client_cert_verified": None, "client_cert_subject": None}
    assert tls_info(req("127.0.0.1"))["tls_version"] == "TLSv1.3"


def test_mqtt_requires_tls13():
    from b1.telemetry.mqtt import tls_context

    ctx = tls_context(None, None, None)
    assert ctx.minimum_version == ssl.TLSVersion.TLSv1_3
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname


def test_security_findings_metric(client, app):
    from tests.test_opsmon import scrape, val

    m = scrape(client)
    assert val(m, "b1_security_findings", level="critical") == sum(f.level == "critical" for f in app.state.security_findings) > 0


def test_machine_accounts_use_client_certificate_as_second_factor(client, app, make_user, monkeypatch):
    """Khi bắt buộc MFA (vận hành), tài khoản máy không nhập được OTP: chứng chỉ máy khách cổng vào đã kiểm là yếu tố thứ hai.
    Chỉ tin khi yêu cầu đến từ cổng vào, và chỉ cho token máy (không có phiên đăng nhập của người)."""
    from b1.identity.roles import Role

    monkeypatch.setattr(app.state.settings, "require_mfa_all", True)
    monkeypatch.setattr(app.state.settings, "trusted_proxies", ["testclient"])
    url = "/ris/v1/stations/RIS-2/policy"
    cert = {"x-b1-client-verify": "SUCCESS", "x-b1-tls-version": "TLSv1.3"}
    _, h = make_user(Role.RIS_STATION, mfa=False, station_id="RIS-2")
    assert client.get(url, headers=h).status_code == 403                    # không có chứng chỉ
    assert client.get(url, headers={**h, **cert}).status_code == 200        # chứng chỉ trạm đã kiểm ở cổng 9443
    assert client.get(url, headers={**h, "x-b1-client-verify": "FAILED:x"}).status_code == 403
    _, hs = make_user(Role.RIS_STATION, mfa=False, station_id="RIS-2", sid="phien-nguoi-dung")
    assert client.get(url, headers={**hs, **cert}).status_code == 403       # token có phiên đăng nhập của người
    _, hp = make_user(Role.CORRIDOR_HEAD, mfa=False)
    assert client.get("/v1/me", headers={**hp, **cert}).status_code == 403  # cán bộ vẫn phải có OTP
    monkeypatch.setattr(app.state.settings, "trusted_proxies", [])
    assert client.get(url, headers={**h, **cert}).status_code == 403        # tiêu đề không đến từ cổng vào


def test_persist_session_is_a_warning_and_reaches_the_web_app(client, app, monkeypatch):
    from b1.config import Settings
    from b1.security.posture import check
    assert "auth.ui_persist_session" in {f.id for f in check(Settings(ui_persist_session=True)) if f.level == "warn"}
    assert client.get("/portal/config.json").json()["persist_session"] is False
    monkeypatch.setattr(app.state.settings, "ui_persist_session", True)
    assert client.get("/portal/config.json").json()["persist_session"] is True
