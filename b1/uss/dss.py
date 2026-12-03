"""Gọi DSS (InterUSS DSS, ASTM F3548-21 `utm.yaml`) và lấy token truy cập của hệ sinh thái UTM.

Token của hệ sinh thái UTM khác token người dùng B1 (OIDC của tỉnh): do máy chủ cấp quyền của hệ sinh thái cấp cho B1 với tư
cách một USS, `aud` là tên máy của DSS hoặc USS được gọi.

- `B1_USS_AUTH_KIND=oauth2`: OAuth 2.0 client credentials (RFC 6749 4.4), `B1_USS_TOKEN_URL`, mã khách hàng và bí mật đọc từ
  `B1_USS_CLIENT_ID`, `B1_USS_CLIENT_SECRET_FILE`.
- `B1_USS_AUTH_KIND=dummy`: máy chủ `interuss/dummy-oauth` của môi trường thử cục bộ (GET /token?...). Không dùng khi vận hành.
"""
from __future__ import annotations

import pathlib
import threading
import time
import urllib.parse

import httpx

SCOPE_SC = "utm.strategic_coordination"
SCOPE_CMSA = "utm.conformance_monitoring_sa"


class DssError(Exception):
    def __init__(self, status: int, detail: str, body: dict | None = None):
        super().__init__(f"DSS {status}: {detail}")
        self.status, self.detail, self.body = status, detail, body or {}


class TokenProvider:
    def __init__(self, settings, client: httpx.Client):
        self.s, self.c = settings, client
        self.cache: dict[tuple[str, str], tuple[str, float]] = {}
        self.lock = threading.Lock()

    def token(self, scope: str, audience: str) -> str:
        key = (scope, audience)
        with self.lock:
            tok, exp = self.cache.get(key, ("", 0.0))
            if tok and exp - 60 > time.time():
                return tok
        if self.s.uss_auth_kind == "dummy":
            r = self.c.get(self.s.uss_token_url, params={"grant_type": "client_credentials", "scope": scope,
                                                          "intended_audience": audience, "issuer": audience,
                                                          "sub": self.s.uss_client_id})
        else:
            secret = pathlib.Path(self.s.uss_client_secret_file).read_text().strip() if self.s.uss_client_secret_file else ""
            r = self.c.post(self.s.uss_token_url, data={"grant_type": "client_credentials", "scope": scope, "audience": audience,
                                                        "resource": audience}, auth=(self.s.uss_client_id, secret))
        r.raise_for_status()
        body = r.json()
        tok = body["access_token"]
        with self.lock:
            self.cache[key] = (tok, time.time() + float(body.get("expires_in", 300)))
        return tok


def audience_of(url: str) -> str:
    return urllib.parse.urlparse(url).hostname or ""


class DssClient:
    def __init__(self, settings, client: httpx.Client | None = None):
        self.s = settings
        self.base = settings.dss_url.rstrip("/")
        self.c = client or httpx.Client(timeout=10)
        self.tokens = TokenProvider(settings, self.c)

    def _req(self, method: str, path: str, json: dict | None = None, scope: str = SCOPE_SC) -> dict:
        tok = self.tokens.token(scope, self.s.dss_audience or audience_of(self.base))
        r = self.c.request(method, self.base + path, json=json, headers={"Authorization": f"Bearer {tok}"})
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.status_code >= 300:
            raise DssError(r.status_code, (body.get("message") if isinstance(body, dict) else None) or r.text[:300], body)
        return body

    # ---- ý định bay ----

    def put_oir(self, entity_id: str, params: dict, ovn: str | None = None, cmsa: bool = False) -> dict:
        """`cmsa`: chuyển sang hoặc ra khỏi Nonconforming/Contingent cần thêm phạm vi giám sát tuân thủ (F3548 SCD0100)."""
        path = f"/dss/v1/operational_intent_references/{entity_id}" + (f"/{ovn}" if ovn else "")
        return self._req("PUT", path, params, f"{SCOPE_SC} {SCOPE_CMSA}" if cmsa else SCOPE_SC)

    def delete_oir(self, entity_id: str, ovn: str) -> dict:
        return self._req("DELETE", f"/dss/v1/operational_intent_references/{entity_id}/{ovn}")

    def get_oir(self, entity_id: str) -> dict:
        return self._req("GET", f"/dss/v1/operational_intent_references/{entity_id}")["operational_intent_reference"]

    def query_oirs(self, volume4d: dict) -> list[dict]:
        return self._req("POST", "/dss/v1/operational_intent_references/query",
                         {"area_of_interest": volume4d}).get("operational_intent_references", [])

    # ---- USS khác ----

    def uss_get(self, base_url: str, path: str) -> dict:
        tok = self.tokens.token(SCOPE_SC, audience_of(base_url))
        r = self.c.get(base_url.rstrip("/") + path, headers={"Authorization": f"Bearer {tok}"})
        r.raise_for_status()
        return r.json()

    def uss_post(self, base_url: str, path: str, body: dict) -> int:
        tok = self.tokens.token(SCOPE_SC, audience_of(base_url))
        r = self.c.post(base_url.rstrip("/") + path, json=body, headers={"Authorization": f"Bearer {tok}"})
        return r.status_code
