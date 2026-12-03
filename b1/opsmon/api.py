"""Kiểm tra sống, sẵn sàng và chỉ số Prometheus (bước 7, giám sát vận hành).

- `GET /healthz`: tiến trình còn chạy (bộ cân bằng tải, Docker). Không đọc CSDL.
- `GET /readyz`: sẵn sàng phục vụ: CSDL, vòng kiểm giám sát chạy đều, kênh MQTT, MAVLink đã cấu hình, khoá ký. 503 khi chưa.
- `GET /metrics`: chỉ số Prometheus. Có `metrics_token` thì đòi `Authorization: Bearer <token>`; không có thì chỉ máy cục bộ
  đọc được. Không có dữ liệu cá nhân hay mã chuyến trong chỉ số.
"""
from __future__ import annotations

import hmac
import time

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from b1.opsmon.metrics import readiness

router = APIRouter(tags=["Giám sát vận hành"])
LOCAL = {"127.0.0.1", "::1", "localhost", "testclient"}


@router.get("/healthz")
def healthz() -> dict:
    return {"ok": True}


@router.get("/readyz", responses={503: {"description": "Chưa sẵn sàng"}})
def readyz(request: Request):
    r = readiness(request.app)
    return JSONResponse(r, status_code=200 if r["ok"] else 503)


@router.get("/metrics", response_class=Response, responses={200: {"content": {"text/plain": {}}}})
def metrics(request: Request) -> Response:
    tok = request.app.state.settings.metrics_token
    if tok:
        got = request.headers.get("authorization", "")
        if not hmac.compare_digest(got.encode(), f"Bearer {tok}".encode()):
            raise HTTPException(401, "cần token đọc chỉ số")
    elif (request.client.host if request.client else "") not in LOCAL:
        raise HTTPException(403, "chưa cấu hình metrics_token: chỉ máy cục bộ đọc được chỉ số")
    return Response(generate_latest(request.app.state.metrics.registry), media_type=CONTENT_TYPE_LATEST)


class HttpMetrics:
    """Đếm yêu cầu HTTP và thời gian xử lý theo mẫu đường dẫn (không theo mã cụ thể). Luồng SSE không tính thời gian."""

    def __init__(self, app, metrics):
        self.app, self.m = app, metrics

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        t0 = time.perf_counter()
        status = {"code": 500}

        async def _send(msg):
            if msg["type"] == "http.response.start":
                status["code"] = msg["status"]
            await send(msg)
        try:
            await self.app(scope, receive, _send)
        finally:
            route = scope.get("route")
            path = getattr(route, "path", None) or ("/portal/static" if scope["path"].startswith("/portal/static") else "unmatched")
            self.m.http_requests.labels(scope["method"], path, str(status["code"])).inc()
            if not path.endswith("/stream"):
                self.m.http_duration.labels(scope["method"], path).observe(time.perf_counter() - t0)
