"""Thông báo đẩy Web Push (RFC 8030, VAPID RFC 8292) cho B1 cài như ứng dụng trên điện thoại.

- Khách hàng: mỗi thông báo trên Cổng (kết quả xếp lịch, duyệt, nhắc việc) đẩy tới máy đã bật thông báo của khách đó.
- Cán bộ: cảnh báo nguy cấp mới hoặc nâng lên nguy cấp đẩy tới máy cán bộ có quyền xác nhận cảnh báo đã bật thông báo.
Gửi trong luồng nền, không làm chậm đường cảnh báo. Máy đã huỷ đăng ký (404, 410) bị xoá khỏi danh sách.
"""
from __future__ import annotations

import base64
import json
import logging
import pathlib
import uuid
from concurrent.futures import ThreadPoolExecutor

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from b1.notify.models import PushSubscription

log = logging.getLogger("b1.push")


def _b64url(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


class PushService:
    def __init__(self, sm: sessionmaker[Session], key_file: str | None, subject: str, *, create: bool = True, sender=None):
        self.sm, self.subject = sm, subject
        self.key_file = key_file
        self.public_key: str | None = None
        self._send = sender  # thay bằng hàm giả khi kiểm thử
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="b1-push")
        if key_file:
            path = pathlib.Path(key_file)
            if not path.exists() and create:
                path.parent.mkdir(parents=True, exist_ok=True)
                pem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
                    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                path.write_bytes(pem)
                path.chmod(0o600)
            if path.exists():
                key = serialization.load_pem_private_key(path.read_bytes(), None)
                self.public_key = _b64url(key.public_key().public_bytes(serialization.Encoding.X962,
                                                                        serialization.PublicFormat.UncompressedPoint))

    @property
    def enabled(self) -> bool:
        return self.public_key is not None

    # ---------- đăng ký ----------
    def subscribe(self, *, user_id: uuid.UUID, customer_id: uuid.UUID | None, scope: str, can_ack: bool,
                  endpoint: str, p256dh: str, auth: str) -> None:
        with self.sm() as s:
            vals = dict(user_id=user_id, customer_id=customer_id, scope=scope, can_ack=can_ack, p256dh=p256dh, auth=auth)
            s.execute(insert(PushSubscription).values(id=uuid.uuid4(), endpoint=endpoint, **vals)
                      .on_conflict_do_update(index_elements=["endpoint"], set_=vals))
            s.commit()

    def unsubscribe(self, *, user_id: uuid.UUID, endpoint: str) -> bool:
        with self.sm() as s:
            n = s.execute(delete(PushSubscription).where(PushSubscription.endpoint == endpoint,
                                                         PushSubscription.user_id == user_id)).rowcount
            s.commit()
            return bool(n)

    # ---------- gửi ----------
    def to_customer(self, customer_id: uuid.UUID, title: str, body: str, url: str = "/portal/#/") -> None:
        self._fanout(PushSubscription.customer_id == customer_id, PushSubscription.scope == "portal",
                     payload={"title": title, "body": body, "url": url, "tag": f"b1-{customer_id}"})

    def to_ops(self, title: str, body: str, url: str = "/ops/live", tag: str | None = None) -> None:
        self._fanout(PushSubscription.scope == "ops", PushSubscription.can_ack.is_(True),
                     payload={"title": title, "body": body, "url": url, "tag": tag or "b1-alert", "urgent": True})

    def _fanout(self, *where, payload: dict) -> None:
        if not self.enabled:
            return
        try:
            with self.sm() as s:
                subs = [(x.endpoint, x.p256dh, x.auth) for x in s.scalars(select(PushSubscription).where(*where)).all()]
        except Exception:  # bảng chưa có hoặc CSDL bận: thông báo đẩy là kênh phụ, không làm hỏng nghiệp vụ
            log.exception("push: không đọc được danh sách máy")
            return
        for sub in subs:
            self._pool.submit(self._deliver, sub, payload)

    def _deliver(self, sub: tuple[str, str, str], payload: dict) -> None:
        endpoint, p256dh, auth = sub
        try:
            send = self._send or self._webpush
            status = send({"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}, json.dumps(payload, ensure_ascii=False),
                          urgent=bool(payload.get("urgent")))
        except Exception:
            log.exception("push: gửi lỗi")
            return
        if status in (404, 410):  # máy đã huỷ đăng ký
            with self.sm() as s:
                s.execute(delete(PushSubscription).where(PushSubscription.endpoint == endpoint))
                s.commit()

    def _webpush(self, info: dict, data: str, *, urgent: bool) -> int:
        from pywebpush import WebPushException, webpush
        try:
            r = webpush(info, data, vapid_private_key=self.key_file, vapid_claims={"sub": self.subject}, ttl=3600,
                        headers={"Urgency": "high" if urgent else "normal"}, timeout=10)
            return r.status_code
        except WebPushException as e:
            return e.response.status_code if e.response is not None else 0

    def drain(self) -> None:
        """Chờ các lần gửi đang chạy xong (kiểm thử)."""
        self._pool.shutdown(wait=True)
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="b1-push")
