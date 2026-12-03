"""Vùng dịch vụ nhận dạng (ISA) B1 đã đăng ký lên DSS theo ASTM F3411-22a. Schema `rid`."""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from b1.db import Base


class ServiceArea(Base):
    """Một ISA của B1 ở DSS. Chuyến B1 có một ISA cho mỗi khối hành lang chuyến dùng (`flight_id`, `block_id`); chuyến thử
    của giao diện kiểm thử InterUSS có một ISA cho mỗi lần nạp (`test_id`). ISA đã xoá giữ lại để tra (`ended_at`)."""
    __tablename__ = "service_area"
    __table_args__ = {"schema": "rid"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    kind: Mapped[str] = mapped_column(String(8), default="b1")       # b1 | test
    flight_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    block_id: Mapped[str | None] = mapped_column(String(40))
    test_id: Mapped[str | None] = mapped_column(String(100), index=True)
    version: Mapped[str | None] = mapped_column(String(200))         # phiên bản ISA ở DSS; None khi chưa tạo được
    extents: Mapped[dict] = mapped_column(JSONB)                     # Volume4D đã gửi
    time_end: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    ended_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
