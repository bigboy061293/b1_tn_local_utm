"""Xác thực USS khác gọi API USS của B1 (`/uss/v1/...`): token của hệ sinh thái UTM, không phải OIDC của tỉnh.

Kiểm chữ ký bằng khoá công khai của máy chủ cấp quyền hệ sinh thái (`B1_USS_JWKS_URL` hoặc `B1_USS_PUBLIC_KEY_FILE`), `aud`
là tên máy của B1 (`B1_USS_AUDIENCES`, mặc định tên máy trong `B1_USS_BASE_URL`), `scope` phải có phạm vi của điểm cuối.
Mọi lần từ chối đều ghi nhật ký truy vết.
"""
from __future__ import annotations

import pathlib
from dataclasses import dataclass

import jwt
from fastapi import HTTPException, Request

from b1.audit.service import Actor
from b1.uss.dss import audience_of


@dataclass(frozen=True)
class UssCaller:
    sub: str
    scopes: frozenset[str]

    def actor(self, ip: str | None) -> Actor:
        return Actor(None, f"uss:{self.sub}", ("uss",), ip)


class EcosystemVerifier:
    def __init__(self, settings):
        self.s = settings
        self._jwk = jwt.PyJWKClient(settings.uss_jwks_url) if settings.uss_jwks_url else None
        self._pem = pathlib.Path(settings.uss_public_key_file).read_bytes() if settings.uss_public_key_file else None
        self.audiences = list(settings.uss_audiences or [audience_of(settings.uss_base_url)])

    @property
    def configured(self) -> bool:
        return bool(self._jwk or self._pem)

    def verify(self, token: str) -> UssCaller:
        key = self._jwk.get_signing_key_from_jwt(token).key if self._jwk else self._pem
        claims = jwt.decode(token, key, algorithms=["RS256", "ES256", "PS256"], audience=self.audiences,
                            issuer=self.s.uss_token_issuer or None,
                            options={"require": ["exp", "sub", "aud"], "verify_iss": bool(self.s.uss_token_issuer)}, leeway=30)
        scope = claims.get("scope") or ""
        scopes = frozenset(scope.split() if isinstance(scope, str) else scope)
        return UssCaller(str(claims["sub"]), scopes)


def require_scope(*accepted: str):
    """Phụ thuộc FastAPI: token hệ sinh thái hợp lệ có ít nhất một phạm vi trong `accepted`."""
    def dep(request: Request) -> UssCaller:
        st = request.app.state
        ip = request.client.host if request.client else None

        def deny(reason: str, status: int) -> HTTPException:
            st.audit.record(Actor(None, "uss:anonymous", ("uss",), ip), "uss.api.authenticate", "denied",
                            detail={"reason": reason, "method": request.method, "path": request.url.path})
            return HTTPException(status, reason)

        auth = request.headers.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            raise deny("thiếu token", 401)
        if not st.settings.uss_enabled or not st.uss_verifier.configured:
            raise deny("API USS chưa bật: không kiểm được token hệ sinh thái", 401)
        try:
            caller = st.uss_verifier.verify(auth[7:].strip())
        except (jwt.PyJWTError, ValueError) as e:
            raise deny(f"token không hợp lệ: {e}", 401)
        if not caller.scopes & set(accepted):
            raise deny(f"thiếu phạm vi {' hoặc '.join(accepted)}", 403)
        return caller
    return dep
