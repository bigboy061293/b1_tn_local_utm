"""Hồ sơ chuyến bay niêm phong (lớp L8, F-10). Schema `records`."""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import BigInteger, DateTime, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from b1.db import Base


class FlightRecord(Base):
    """Một phiên bản gói hồ sơ của một chuyến: tệp ZIP ở kho ghi một lần, mã băm SHA-256 và chữ ký của B1 ở đây.

    Không sửa được (trigger chặn UPDATE). Cần lập lại thì thêm phiên bản mới; báo cáo, phát lại trỏ tới đúng phiên bản đã dùng.
    """
    __tablename__ = "flight_record"
    __table_args__ = (UniqueConstraint("flight_id", "version"), {"schema": "records"})
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    flight_id: Mapped[uuid.UUID] = mapped_column(index=True)
    version: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(300))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=text("clock_timestamp()"))
    created_by: Mapped[uuid.UUID | None] = mapped_column()
    created_by_label: Mapped[str] = mapped_column(String(200))
    window_start: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    sample_count: Mapped[int] = mapped_column(Integer)
    storage: Mapped[str] = mapped_column(String(20))
    storage_key: Mapped[str] = mapped_column(String(300))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    manifest: Mapped[dict] = mapped_column(JSONB)
    signature: Mapped[str] = mapped_column(String(2000))  # JWS ES256 của B1 trên (mã gói, chuyến, phiên bản, sha256)


GUARD_SQL = """
CREATE OR REPLACE FUNCTION records.forbid_update() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'records.flight_record không sửa được; lập phiên bản mới';
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS flight_record_no_update ON records.flight_record;
CREATE TRIGGER flight_record_no_update BEFORE UPDATE ON records.flight_record
  FOR EACH ROW EXECUTE FUNCTION records.forbid_update();
"""
