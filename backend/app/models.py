from datetime import datetime, timezone
from typing import Any
from uuid import uuid4
from sqlalchemy import (
    String,
    DateTime,
    Boolean,
    ForeignKey,
    UniqueConstraint,
    JSON,
    LargeBinary,
)
from sqlalchemy.dialects.mysql import MEDIUMBLOB
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def uid() -> str:
    return str(uuid4())


def ref(table: str) -> Mapped[str]:
    return mapped_column(
        String(36),
        ForeignKey(table + ".id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


class Record(Base):
    __abstract__ = True
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now, nullable=False)


class User(Record):
    __tablename__ = "users"
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_super_admin: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", nullable=False)


class Token(Record):
    __abstract__ = True
    user_id: Mapped[str] = ref("users")
    digest: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)


class Refresh(Token):
    __tablename__ = "refresh_tokens"


class Reset(Token):
    __tablename__ = "password_reset_tokens"


class Verify(Token):
    __tablename__ = "email_verification_tokens"


class Business(Record):
    __tablename__ = "businesses"
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    profile: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime)
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime)


class Member(Record):
    __tablename__ = "business_members"
    __table_args__ = (UniqueConstraint("business_id", "user_id"),)
    business_id: Mapped[str] = ref("businesses")
    user_id: Mapped[str] = ref("users")
    role: Mapped[str] = mapped_column(String(20), nullable=False)


class Audit(Record):
    __tablename__ = "audit_logs"
    actor: Mapped[str | None] = mapped_column(String(36), index=True)
    business_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("businesses.id"), index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)


class BusinessAsset(Record):
    __tablename__ = "business_assets"
    __table_args__ = (UniqueConstraint("business_id", "kind"),)
    business_id: Mapped[str] = ref("businesses")
    kind: Mapped[str] = mapped_column(String(24), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    data: Mapped[bytes] = mapped_column(
        LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb"), nullable=False
    )
