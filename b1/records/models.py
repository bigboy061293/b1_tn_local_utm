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


class TestReport(Base):
    """Báo cáo kết quả bay thử của một chuyến, dựa trên đúng một phiên bản gói hồ sơ (`record_id`).

    draft → signed. Bản nháp B1 tự lập ngay khi có gói (≤1 giờ sau hạ cánh); người viết sửa phần văn bản (mục tiêu, kết luận,
    ghi chú); Trưởng bộ phận ký. Đã ký thì không sửa (trigger); cần đính chính thì lập phiên bản mới.
    """
    __tablename__ = "test_report"
    __table_args__ = (UniqueConstraint("flight_id", "version"), {"schema": "records"})
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    flight_id: Mapped[uuid.UUID] = mapped_column(index=True)
    version: Mapped[int] = mapped_column(Integer)
    record_id: Mapped[uuid.UUID] = mapped_column()
    record_sha256: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(10), default="draft")  # draft | signed
    landed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    draft_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    content: Mapped[dict] = mapped_column(JSONB)                   # số liệu 11 nhóm do B1 tính
    text_: Mapped[dict] = mapped_column("text", JSONB, default=dict)  # objectives, conclusion, notes{nhóm: ghi chú}
    edited_by_label: Mapped[str | None] = mapped_column(String(200))
    edited_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    signed_by: Mapped[uuid.UUID | None] = mapped_column()
    signed_by_label: Mapped[str | None] = mapped_column(String(200))
    signed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    pdf_key: Mapped[str | None] = mapped_column(String(300))
    pdf_sha256: Mapped[str | None] = mapped_column(String(64))
    signature: Mapped[str | None] = mapped_column(String(2000))


class PeriodReport(Base):
    """Báo cáo tháng hoặc báo cáo đột xuất (F-09): số liệu theo kỳ do B1 tính từ các dịch vụ, phần văn bản do người viết,
    Trưởng bộ phận ký. draft → signed; đã ký thì không sửa (trigger), cần đính chính thì lập báo cáo đột xuất mới."""
    __tablename__ = "period_report"
    __table_args__ = {"schema": "records"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    ref: Mapped[str] = mapped_column(String(40), unique=True)   # BCT-YYYY-MM | BCDX-YYYYMMDD-xxxx
    kind: Mapped[str] = mapped_column(String(10))                # monthly | ad_hoc
    period_start: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(String(500))      # báo cáo đột xuất: ai yêu cầu, vì sao
    state: Mapped[str] = mapped_column(String(10), default="draft")
    content: Mapped[dict] = mapped_column(JSONB)
    computed_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    text_: Mapped[dict] = mapped_column("text", JSONB, default=dict)  # summary, notes{nhóm: ghi chú}
    created_by_label: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True))
    edited_by_label: Mapped[str | None] = mapped_column(String(200))
    edited_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    signed_by: Mapped[uuid.UUID | None] = mapped_column()
    signed_by_label: Mapped[str | None] = mapped_column(String(200))
    signed_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    pdf_key: Mapped[str | None] = mapped_column(String(300))
    pdf_sha256: Mapped[str | None] = mapped_column(String(64))
    signature: Mapped[str | None] = mapped_column(String(2000))


GUARD_SQL = """
CREATE OR REPLACE FUNCTION records.forbid_update() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'records.flight_record không sửa được; lập phiên bản mới';
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS flight_record_no_update ON records.flight_record;
CREATE TRIGGER flight_record_no_update BEFORE UPDATE ON records.flight_record
  FOR EACH ROW EXECUTE FUNCTION records.forbid_update();
CREATE OR REPLACE FUNCTION records.forbid_signed_change() RETURNS trigger AS $$
BEGIN
  IF OLD.state = 'signed' THEN
    RAISE EXCEPTION 'báo cáo đã ký không sửa được; lập phiên bản mới';
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS test_report_signed_frozen ON records.test_report;
CREATE TRIGGER test_report_signed_frozen BEFORE UPDATE OR DELETE ON records.test_report
  FOR EACH ROW EXECUTE FUNCTION records.forbid_signed_change();
DROP TRIGGER IF EXISTS period_report_signed_frozen ON records.period_report;
CREATE TRIGGER period_report_signed_frozen BEFORE UPDATE OR DELETE ON records.period_report
  FOR EACH ROW EXECUTE FUNCTION records.forbid_signed_change();
"""
