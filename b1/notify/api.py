from __future__ import annotations

import datetime as dt
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from b1.auth import Principal, has, require
from b1.db import get_session
from b1.identity.roles import Perm
from b1.notify.models import Notification
from b1.registry.api import dump, my_customer

router = APIRouter(prefix="/v1/notifications", tags=["Thông báo"])


@router.get("")
def list_notifications(request: Request, unread: bool = False, p: Principal = Depends(require(Perm.REQUEST_OWN)),
                       s: Session = Depends(get_session)) -> dict:
    c = my_customer(request, p)
    if c is None:
        return {"items": []}
    q = select(Notification).where(Notification.customer_id == c.id)
    if unread:
        q = q.where(Notification.read_at.is_(None))
    return {"items": [dump(n) for n in s.scalars(q.order_by(Notification.created_at.desc()).limit(200)).all()]}


@router.post("/read-all")
def mark_all_read(request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN)), s: Session = Depends(get_session)) -> dict:
    c = my_customer(request, p)
    if c is None:
        return {"read": 0}
    n = s.execute(update(Notification).where(Notification.customer_id == c.id, Notification.read_at.is_(None))
                  .values(read_at=dt.datetime.now(dt.timezone.utc)))
    s.commit()
    return {"read": n.rowcount}


@router.post("/{notification_id}/read")
def mark_read(notification_id: uuid.UUID, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN)),
              s: Session = Depends(get_session)) -> dict:
    c = my_customer(request, p)
    n = s.get(Notification, notification_id)
    if n is None or c is None or n.customer_id != c.id:
        raise HTTPException(404, "không có")
    n.read_at = n.read_at or dt.datetime.now(dt.timezone.utc)
    s.commit()
    return dump(n)


# ---------- thông báo đẩy (Web Push) ----------
push_router = APIRouter(prefix="/v1/push", tags=["Thông báo"])


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class PushSubIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000, pattern=r"^https://")
    keys: PushKeys
    scope: str = Field(pattern=r"^(portal|ops)$")


@push_router.get("/config")
def push_config(request: Request) -> dict:
    """Khoá công khai VAPID để trình duyệt đăng ký nhận thông báo đẩy. enabled=false khi máy chủ chưa có khoá."""
    push = request.app.state.push
    return {"enabled": push.enabled, "public_key": push.public_key}


@push_router.post("/subscriptions", status_code=201)
def push_subscribe(body: PushSubIn, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN, Perm.ALERT_ACK))) -> dict:
    """Máy này nhận thông báo đẩy. Khách hàng: thông báo của Cổng. Cán bộ có quyền xác nhận cảnh báo: báo động nguy cấp.
    Tài khoản chỉ đọc (cơ quan quản lý, kiểm toán) không đăng ký được (AT-12)."""
    push = request.app.state.push
    if not push.enabled:
        raise HTTPException(503, "máy chủ chưa bật thông báo đẩy")
    customer = my_customer(request, p) if body.scope == "portal" and has(p, Perm.REQUEST_OWN) else None
    if body.scope == "portal" and customer is None:
        raise HTTPException(403, "chỉ tài khoản khách hàng nhận thông báo của Cổng")
    can_ack = has(p, Perm.ALERT_ACK)
    push.subscribe(user_id=p.user_id, customer_id=customer.id if customer else None, scope=body.scope, can_ack=can_ack,
                   endpoint=body.endpoint, p256dh=body.keys.p256dh, auth=body.keys.auth)
    return {"scope": body.scope, "alerts": body.scope == "ops" and can_ack}


class PushUnsubIn(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)


@push_router.post("/subscriptions/remove")
def push_unsubscribe(body: PushUnsubIn, request: Request, p: Principal = Depends(require(Perm.REQUEST_OWN, Perm.ALERT_ACK))) -> dict:
    return {"removed": request.app.state.push.unsubscribe(user_id=p.user_id, endpoint=body.endpoint)}
