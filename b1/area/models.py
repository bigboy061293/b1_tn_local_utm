"""Vùng bay khu vực khách hàng khai khi đặt lịch (một vùng cho mỗi yêu cầu bay loại area)."""
from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import DateTime, Float, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from b1.db import Base


class OperatingArea(Base):
    __tablename__ = "operating_area"
    __table_args__ = {"schema": "area"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    block_id: Mapped[str] = mapped_column(String(20), unique=True)     # KV-xxxxxxxx: mã khối khi vùng được xếp lịch
    request_id: Mapped[uuid.UUID] = mapped_column(unique=True)          # scheduling.flight_request (kind = area)
    customer_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(80))
    geometry: Mapped[dict] = mapped_column(JSONB)                       # GeoJSON Polygon WGS84, vòng ngoài ngược chiều kim đồng hồ
    declared: Mapped[dict] = mapped_column(JSONB)                       # khách khai nguyên văn (đa giác hoặc tâm + bán kính)
    floor_m: Mapped[float] = mapped_column(Float)
    floor_ref: Mapped[str] = mapped_column(String(8), default="AGL")
    ceiling_m: Mapped[float] = mapped_column(Float)
    ceiling_ref: Mapped[str] = mapped_column(String(8), default="AGL")
    area_m2: Mapped[float] = mapped_column(Float)
    span_m: Mapped[float] = mapped_column(Float)
    checks: Mapped[dict] = mapped_column(JSONB, default=dict)           # kết quả kiểm ràng buộc lúc nộp (cảnh báo, ràng buộc chạm)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
