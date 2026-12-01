"""Thiết bị nhận dạng qua mạng trên phương tiện bay (I-10, chờ duyệt). Schema `netrid`."""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import BigInteger, DateTime, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from b1.db import Base

NOW = text("clock_timestamp()")


class NetridDevice(Base):
    """Thiết bị Network Remote ID do hành lang cấp hoặc chấp thuận, gắn với một UAS ID.

    B1 xác thực thiết bị bằng khoá công khai đã đăng ký (mỗi yêu cầu có chữ ký của thiết bị); thiết bị xác thực B1 bằng
    chữ ký trên bản tin can thiệp (khoá ở /v1/signing-keys). `downlink_seq` tăng với mỗi bản tin can thiệp B1 lập cho thiết bị.
    """
    __tablename__ = "device"
    __table_args__ = {"schema": "netrid"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    device_id: Mapped[str] = mapped_column(String(64), unique=True)   # số sê-ri thiết bị
    uas_id: Mapped[str] = mapped_column(String(64), index=True)
    profile: Mapped[str] = mapped_column(String(20))                  # identification | guardian (nhận dạng | giám hộ)
    public_jwk: Mapped[dict] = mapped_column(JSONB)                   # EC P-256, ES256
    note: Mapped[str | None] = mapped_column(String(500))
    state: Mapped[str] = mapped_column(String(10), default="active")  # active | revoked
    approved_by: Mapped[uuid.UUID | None] = mapped_column()
    approved_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=NOW)
    revoked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    downlink_seq: Mapped[int] = mapped_column(BigInteger, default=0)
    last_seen_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    last_status: Mapped[dict] = mapped_column(JSONB, default=dict)    # nhịp tim gần nhất: sẵn sàng, liên kết bộ điều khiển bay, vị trí
