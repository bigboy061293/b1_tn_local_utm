"""Lệnh tới phương tiện, thang dừng 3 cấp (F-07), nhiệm vụ an ninh – quốc phòng (F-08). Schema `control`."""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import BigInteger, DateTime, Identity, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from b1.db import Base

NOW = text("clock_timestamp()")


class Command(Base):
    """Một lệnh B1 gửi tới một phương tiện (qua trạm điều khiển của khách).

    Ba mốc đo: B1 gửi (`sent_at`, lần phát đầu trên một kênh), khách xác nhận (`acked_at`), B1 thấy phương tiện thi hành qua
    telemetry (`executing_at`), rồi xong (`completed_at`: đã hạ cánh, hoặc đã đứng yên với HOLD).

    issued → sent → acknowledged → executing → completed; hoặc rejected (khách từ chối), failed (quá hạn), superseded (có lệnh
    mới hơn cho cùng chuyến), cancelled (lệnh dừng được gỡ trước khi thi hành).
    """
    __tablename__ = "command"
    __table_args__ = {"schema": "control"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True), unique=True)  # thứ tự cho kênh hỏi vòng HTTPS
    flight_id: Mapped[uuid.UUID] = mapped_column(index=True)
    uas_id: Mapped[str] = mapped_column(String(64))
    customer_id: Mapped[uuid.UUID | None] = mapped_column()
    kind: Mapped[str] = mapped_column(String(10))            # HOLD | RTL | LAND
    source: Mapped[str] = mapped_column(String(20))          # stop_order | mission | geofence
    stop_order_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    reason: Mapped[str] = mapped_column(String(500))
    issued_by: Mapped[uuid.UUID | None] = mapped_column()    # None = hệ thống (tự động khi vượt rào)
    issued_by_label: Mapped[str] = mapped_column(String(200))
    issued_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=NOW)
    expires_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    payload: Mapped[dict] = mapped_column(JSONB)             # nội dung đã ký
    signature: Mapped[str] = mapped_column(Text)             # JWS ES256 của B1 trên `payload`
    state: Mapped[str] = mapped_column(String(14), default="issued")
    sends: Mapped[list] = mapped_column(JSONB, default=list)  # [{"channel", "at", "detail"}]
    sent_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    acked_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    ack_channel: Mapped[str | None] = mapped_column(String(10))
    ack_result: Mapped[str | None] = mapped_column(String(10))  # accepted | rejected
    ack_detail: Mapped[str | None] = mapped_column(String(300))
    executing_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    evidence: Mapped[dict] = mapped_column(JSONB, default=dict)  # mẫu telemetry làm bằng chứng thi hành
    closed_reason: Mapped[str | None] = mapped_column(String(200))


class StopOrder(Base):
    """Lệnh dừng: cấp 1 dừng thiết bị (một chuyến), cấp 2 dừng khối, cấp 3 dừng toàn hành lang.

    Cấp 2, 3 giữ hiệu lực tới khi mở lại; mở lại phải ghi văn bản xác nhận của Ban công tác liên ngành.
    """
    __tablename__ = "stop_order"
    __table_args__ = {"schema": "control"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    ref: Mapped[str] = mapped_column(String(24), unique=True)  # LD-YYYYMMDD-NNN
    level: Mapped[int] = mapped_column(Integer)
    flight_id: Mapped[uuid.UUID | None] = mapped_column()    # cấp 1
    block_id: Mapped[str | None] = mapped_column(String(20))  # cấp 2
    action: Mapped[str] = mapped_column(String(10))           # HOLD | RTL | LAND cho chuyến đang bay
    reason: Mapped[str] = mapped_column(String(500))
    mission_id: Mapped[uuid.UUID | None] = mapped_column()
    issued_by: Mapped[uuid.UUID] = mapped_column()
    issued_by_label: Mapped[str] = mapped_column(String(200))
    issued_roles: Mapped[list] = mapped_column(JSONB, default=list)
    issued_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=NOW)
    state: Mapped[str] = mapped_column(String(10), default="active")  # active | lifted; cấp 1: done
    command_ids: Mapped[list] = mapped_column(JSONB, default=list)
    suspended_flight_ids: Mapped[list] = mapped_column(JSONB, default=list)  # đã cho phép cất cánh, chưa bay: rút lại
    lifted_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    lifted_by: Mapped[uuid.UUID | None] = mapped_column()
    lift_confirmation: Mapped[dict | None] = mapped_column(JSONB)  # văn bản xác nhận của Ban công tác liên ngành


class Mission(Base):
    """Nhiệm vụ an ninh – quốc phòng: vùng (khối) và khung giờ hành lang phục vụ nhiệm vụ."""
    __tablename__ = "mission"
    __table_args__ = {"schema": "control"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    ref: Mapped[str] = mapped_column(String(24), unique=True)  # NV-YYYYMMDD-NNN
    request_reference: Mapped[str] = mapped_column(String(200))  # số văn bản yêu cầu
    requesting_agency: Mapped[str] = mapped_column(String(200))
    block_ids: Mapped[list] = mapped_column(JSONB)
    starts_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    note: Mapped[str | None] = mapped_column(String(1000))
    state: Mapped[str] = mapped_column(String(10), default="active")  # active | ended
    activated_by: Mapped[uuid.UUID] = mapped_column()
    activated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=NOW)
    stop_order_ids: Mapped[list] = mapped_column(JSONB, default=list)
    cancelled_flights: Mapped[list] = mapped_column(JSONB, default=list)  # [{"flight_id", "queue_no", "state_before"}]
    ended_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    ended_by: Mapped[uuid.UUID | None] = mapped_column()


class Counter(Base):
    __tablename__ = "counter"
    __table_args__ = {"schema": "control"}
    key: Mapped[str] = mapped_column(String(20), primary_key=True)  # LD-YYYYMMDD, NV-YYYYMMDD
    last: Mapped[int] = mapped_column(Integer, default=0)
