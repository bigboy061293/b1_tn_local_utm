from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from b1.notify.models import Notification


class NotifyService:
    def __init__(self, sm: sessionmaker[Session], push=None):
        self.sm = sm
        self.push = push  # PushService: đẩy thông báo mới tới máy đã bật thông báo của khách

    def notify(self, customer_id: uuid.UUID, kind: str, title: str, body: str, *, ref: str | None = None,
               dedup_key: str | None = None) -> bool:
        """Trả True nếu tạo mới; False nếu đã có thông báo cùng dedup_key."""
        with self.sm() as s:
            res = s.execute(insert(Notification).values(
                id=uuid.uuid4(), customer_id=customer_id, kind=kind, ref=ref, title=title[:200], body=body[:2000],
                dedup_key=dedup_key or str(uuid.uuid4())).on_conflict_do_nothing(index_elements=["dedup_key"])
                .returning(Notification.id)).first()
            s.commit()
        if res is not None and self.push is not None:
            self.push.to_customer(customer_id, title[:200], body[:300])
        return res is not None

    def history(self, customer_ids: set[uuid.UUID], refs: list[str], kinds: tuple[str, ...]) -> dict[str, list[tuple[uuid.UUID, str]]]:
        """Các thông báo (id, loại) thuộc `kinds` của từng `ref`, cũ trước mới sau."""
        out: dict[str, list[tuple[uuid.UUID, str]]] = {}
        if refs:
            with self.sm() as s:
                for n in s.execute(select(Notification.id, Notification.ref, Notification.kind).where(
                        Notification.customer_id.in_(customer_ids), Notification.ref.in_(refs), Notification.kind.in_(kinds)).order_by(Notification.created_at)):
                    out.setdefault(n.ref, []).append((n.id, n.kind))
        return out
