from __future__ import annotations

import datetime as dt
import uuid

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from b1.db import Base


class Organization(Base):
    __tablename__ = "organization"
    __table_args__ = {"schema": "identity"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    kind: Mapped[str] = mapped_column(String(20))  # corridor | customer | regulator | auditor
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class UserAccount(Base):
    """Một người, một tài khoản (cấm tài khoản dùng chung). `subject` là claim `sub` của bên cấp danh tính."""
    __tablename__ = "user_account"
    __table_args__ = (UniqueConstraint("issuer", "subject"), {"schema": "identity"})
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    issuer: Mapped[str] = mapped_column(String(300))
    subject: Mapped[str] = mapped_column(String(300))
    display_name: Mapped[str] = mapped_column(String(200))
    org_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("identity.organization.id"))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | disabled
    expires_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))  # tài khoản khách hết hạn theo đợt thử
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class RoleAssignment(Base):
    __tablename__ = "role_assignment"
    __table_args__ = {"schema": "identity"}
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("identity.user_account.id"), index=True)
    role: Mapped[str] = mapped_column(String(40))
    area_scope: Mapped[str] = mapped_column(String(40), default="corridor-tn")  # để mở rộng toàn tỉnh
    valid_from: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    valid_to: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    granted_by: Mapped[uuid.UUID | None] = mapped_column()


class RegistrationRequest(Base):
    """Yêu cầu cấp tài khoản B1 của một người đã có danh tính ở bên cấp danh tính (đăng nhập được nhưng chưa có tài khoản).

    Người dùng không tự cấp vai trò: kỹ sư công nghệ thông tin duyệt, chọn vai trò thật sự cấp (có thể khác vai trò xin)."""
    __tablename__ = "registration_request"
    __table_args__ = (
        # Mỗi danh tính chỉ một yêu cầu đang chờ.
        Index("registration_one_pending", "issuer", "subject", unique=True, postgresql_where=text("status = 'pending'")),
        {"schema": "identity"},
    )
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    issuer: Mapped[str] = mapped_column(String(300))
    subject: Mapped[str] = mapped_column(String(300))
    display_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(254))
    phone: Mapped[str | None] = mapped_column(String(30))
    org_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("identity.organization.id"))
    org_note: Mapped[str | None] = mapped_column(String(200))  # tên đơn vị khi chưa có trong B1
    requested_roles: Mapped[list] = mapped_column(JSONB, default=list)
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | approved | rejected | withdrawn
    mfa_at_request: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[uuid.UUID | None] = mapped_column()
    decision_note: Mapped[str | None] = mapped_column(Text)
    user_id: Mapped[uuid.UUID | None] = mapped_column()  # tài khoản tạo ra khi duyệt
