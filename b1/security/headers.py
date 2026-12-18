"""Tiêu đề an ninh cho mọi phản hồi HTTP của B1 (Mục 8.3).

- CSP chỉ cho chạy mã của chính B1 (`script-src 'self'`), kết nối tới B1 và bên cấp danh tính, không cho nhúng trang vào
  khung. Kiểu dáng nội dòng được phép vì giao diện dùng thuộc tính `style`.
- `nosniff`, không gửi Referer, không lưu đệm phản hồi API (có dữ liệu cá nhân, vị trí).
- HSTS khi vận hành thật (B1 nằm sau cổng vào TLS).
Trang tài liệu API (/docs, /redoc) tải mã từ CDN nên không gắn CSP.
"""
from __future__ import annotations

import urllib.parse

NO_CSP = ("/docs", "/redoc")


def _origin(url: str | None) -> str:
    if not url:
        return ""
    u = urllib.parse.urlparse(url)
    return f"{u.scheme}://{u.netloc}" if u.scheme and u.netloc else ""


class SecurityHeaders:
    def __init__(self, app, settings):
        self.app = app
        idp = _origin(settings.oidc_issuer)
        tiles = " ".join(sorted({o for o in (_origin(getattr(settings, k, "")) for k in ("map_satellite_url", "map_boundaries_url"))
                                 if o}))
        self.csp = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                    f"img-src 'self' data: blob: {tiles}".rstrip() + "; "
                    f"connect-src 'self' {idp}".rstrip() + "; frame-ancestors 'none'; base-uri 'none'; object-src 'none'; "
                    f"form-action 'self' {idp}".rstrip()).encode()
        self.hsts = settings.deployment == "production"

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]

        async def _send(msg):
            if msg["type"] == "http.response.start":
                h = list(msg.get("headers", []))
                have = {k.lower() for k, _ in h}
                add = [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"),
                       (b"x-frame-options", b"DENY")]
                if not path.startswith(NO_CSP):
                    add.append((b"content-security-policy", self.csp))
                if not path.startswith("/portal/static"):
                    add.append((b"cache-control", b"no-store"))
                if self.hsts:
                    add.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                h += [(k, v) for k, v in add if k not in have]
                msg = {**msg, "headers": h}
            await send(msg)
        await self.app(scope, receive, _send)
