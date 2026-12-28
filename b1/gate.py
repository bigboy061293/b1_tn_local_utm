"""Giới hạn số yêu cầu HTTP dùng CSDL cùng lúc (gop-y #81).

Một yêu cầu có thể giữ nhiều kết nối CSDL lồng nhau: phiên của route, phiên của dịch vụ, phiên của dịch vụ mà nó gọi. Khi số yêu cầu
cùng lúc bằng số kết nối của pool, mỗi yêu cầu giữ một kết nối và chờ kết nối thứ hai: mọi yêu cầu đứng tới khi pool hết giờ chờ (30
giây) rồi trả 500, kể cả của người khác. Ở đây số yêu cầu cùng lúc nhân độ lồng sâu nhất luôn nằm trong sức chứa của pool, nên không
bao giờ có vòng chờ; yêu cầu đến thêm xếp hàng ngắn trước khi chạm CSDL.

Hồ sơ, đặt lịch, thông báo (người dùng mở trang) có hàng riêng, để không chiếm chỗ của telemetry, cảnh báo và lệnh dừng.
"""
from __future__ import annotations

import asyncio
import weakref
from urllib.parse import parse_qs

OFFICE_SLOTS, LIVE_SLOTS = 4, 8   # số yêu cầu cùng lúc: hồ sơ và đặt lịch; phần còn lại
MAX_NESTED = 4                    # số kết nối lồng nhau nhiều nhất một yêu cầu giữ (đo trên bộ kiểm thử: 3)
SPARE = 12                        # luồng SSE, hỏi vòng dài, vòng giám sát, MAVLink, MQTT: mỗi lần dùng rất ngắn
POOL_CAPACITY = (OFFICE_SLOTS + LIVE_SLOTS) * MAX_NESTED + SPARE

OFFICE = ("/v1/scheduling", "/v1/registry", "/v1/area", "/v1/notifications", "/v1/registrations", "/v1/organizations", "/v1/users")
FREE = ("/healthz", "/readyz", "/metrics", "/portal", "/ops")  # không dùng CSDL, hoặc phải trả lời cả khi đang tải nặng


class DbGate:
    def __init__(self, app, office: int = OFFICE_SLOTS, live: int = LIVE_SLOTS):
        self.app, self.sizes = app, {"office": office, "live": live}
        self._loops: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()  # khoá asyncio gắn với một vòng lặp

    @staticmethod
    def lane(scope) -> str | None:
        path = scope["path"]
        if path == "/" or path.startswith(FREE) or path.endswith("/stream"):
            return None
        # Hỏi vòng dài chờ lệnh tới 25 giây mà không giữ kết nối: không được chiếm chỗ trong lúc chờ.
        if scope["method"] == "GET" and parse_qs(scope.get("query_string", b"").decode("latin-1")).get("wait", ["0"])[0] not in ("0", "0.0"):
            return None
        return "office" if path.startswith(OFFICE) else "live"

    async def __call__(self, scope, receive, send):
        lane = self.lane(scope) if scope["type"] == "http" else None
        if lane is None:
            return await self.app(scope, receive, send)
        loop = asyncio.get_running_loop()
        gates = self._loops.get(loop)
        if gates is None:
            gates = self._loops[loop] = {k: asyncio.Semaphore(n) for k, n in self.sizes.items()}
        async with gates[lane]:
            await self.app(scope, receive, send)
