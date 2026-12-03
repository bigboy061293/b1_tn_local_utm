"""Ý định bay F3548 của các chuyến B1 (Đặc tả Mục 7.1, bảng operational_intent)."""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from b1.db import Base


class OperationalIntent(Base):
    """Một ý định bay của B1 trong DSS. `id` là EntityID ở DSS. `state` là trạng thái B1 muốn có; `dss_state` là trạng thái DSS
    đã nhận (lệch nhau thì vòng đồng bộ gửi lại). Ý định đã kết thúc giữ lại để tra (`ended_at`)."""
    __tablename__ = "operational_intent"
    __table_args__ = {"schema": "uss"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    flight_id: Mapped[uuid.UUID] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(8), default="b1", server_default="b1")  # b1 | test (giao diện kiểm thử InterUSS)
    state: Mapped[str] = mapped_column(String(14))             # Accepted | Activated | Nonconforming | Contingent | Ended
    dss_state: Mapped[str | None] = mapped_column(String(14))
    ovn: Mapped[str | None] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=0)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    volumes: Mapped[list] = mapped_column(JSONB)                # Volume4D[] theo utm.yaml
    off_nominal_volumes: Mapped[list] = mapped_column(JSONB, default=list)  # khi Nonconforming, Contingent
    subscription_id: Mapped[str | None] = mapped_column(String(64))
    uss_availability: Mapped[str | None] = mapped_column(String(12))   # theo DSS (Unknown | Normal | Down)
    flight_version: Mapped[int] = mapped_column(Integer, default=0)   # phiên bản chuyến đã dùng để dựng volumes
    last_error: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    synced_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))


class ForeignIntent(Base):
    """Ý định bay của USS khác mà B1 biết: nhận qua thông báo (`POST /uss/v1/operational_intents`) hoặc tự hỏi USS quản lý.
    Dùng để lấy OVN cho khoá và kiểm xung đột chiến lược. Ý định bị xoá giữ `deleted_at`."""
    __tablename__ = "foreign_intent"
    __table_args__ = {"schema": "uss"}
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    manager: Mapped[str | None] = mapped_column(String(200))
    uss_base_url: Mapped[str | None] = mapped_column(String(500))
    ovn: Mapped[str | None] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=0)
    state: Mapped[str | None] = mapped_column(String(14))
    priority: Mapped[int] = mapped_column(Integer, default=0)
    volumes: Mapped[list] = mapped_column(JSONB, default=list)
    off_nominal_volumes: Mapped[list] = mapped_column(JSONB, default=list)
    source: Mapped[str] = mapped_column(String(10))            # notify | fetch
    received_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
