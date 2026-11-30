"""Báo cáo sự cố (F-09): bản nháp B1 tự lập trong 5 phút, người trực bổ sung và ký trước phút thứ 10. Schema `incident`."""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import DateTime, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from b1.db import Base


class Incident(Base):
    __tablename__ = "incident"
    __table_args__ = {"schema": "incident"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    ref: Mapped[str] = mapped_column(String(24), unique=True)  # SC-YYYYMMDD-NNN
    kind: Mapped[str] = mapped_column(String(20))   # stop_order | mission | geofence | command_failure | manual
    severity: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(300))
    started_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))  # thời điểm sự cố (mốc tính 5 và 10 phút)
    flight_ids: Mapped[list] = mapped_column(JSONB, default=list)
    links: Mapped[dict] = mapped_column(JSONB, default=dict)  # stop_order_ids, mission_id, command_ids, alert_ids
    draft: Mapped[dict | None] = mapped_column(JSONB)
    draft_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(10), default="draft")  # draft | submitted
    narrative: Mapped[str | None] = mapped_column(Text)
    record: Mapped[dict | None] = mapped_column(JSONB)
    record_sha256: Mapped[str | None] = mapped_column(String(64))
    signature: Mapped[str | None] = mapped_column(Text)
    signed_by: Mapped[uuid.UUID | None] = mapped_column()
    signed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"))


class Counter(Base):
    __tablename__ = "counter"
    __table_args__ = {"schema": "incident"}
    key: Mapped[str] = mapped_column(String(20), primary_key=True)
    last: Mapped[int] = mapped_column(Integer, default=0)
