from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import (
    Column,
    String,
    DateTime,
    Boolean,
    ForeignKey,
    UniqueConstraint,
    JSON,
    LargeBinary,
)
from sqlalchemy.dialects.mysql import MEDIUMBLOB
from .database import Base


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def uid():
    return str(uuid4())


def ref(table):
    return Column(
        String(36),
        ForeignKey(table + ".id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


class Record(Base):
    __abstract__ = True
    id = Column(String(36), primary_key=True, default=uid)
    created_at = Column(DateTime, default=now, nullable=False)
    updated_at = Column(DateTime, default=now, onupdate=now, nullable=False)


class User(Record):
    __tablename__ = "users"
    name = Column(String(100), nullable=False)
    email = Column(String(254), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    verified = Column(Boolean, default=False, nullable=False)
    active = Column(Boolean, default=True, nullable=False)
    is_super_admin = Column(Boolean, default=False, server_default="0", nullable=False)


class Token(Record):
    __abstract__ = True
    user_id = ref("users")
    digest = Column(String(64), unique=True, nullable=False)
    expires = Column(DateTime, nullable=False, index=True)


class Refresh(Token):
    __tablename__ = "refresh_tokens"


class Reset(Token):
    __tablename__ = "password_reset_tokens"


class Verify(Token):
    __tablename__ = "email_verification_tokens"


class Business(Record):
    __tablename__ = "businesses"
    name = Column(String(120), nullable=False)
    profile = Column(JSON, nullable=False, default=dict)
    deleted_at = Column(DateTime)
    suspended_at = Column(DateTime)


class Member(Record):
    __tablename__ = "business_members"
    __table_args__ = (UniqueConstraint("business_id", "user_id"),)
    business_id = ref("businesses")
    user_id = ref("users")
    role = Column(String(20), nullable=False)


class Audit(Record):
    __tablename__ = "audit_logs"
    actor = Column(String(36), index=True)
    business_id = Column(String(36), ForeignKey("businesses.id"), index=True)
    action = Column(String(80), nullable=False)


class BusinessAsset(Record):
    __tablename__ = "business_assets"
    __table_args__ = (UniqueConstraint("business_id", "kind"),)
    business_id = ref("businesses")
    kind = Column(String(24), nullable=False)
    mime_type = Column(String(64), nullable=False)
    data = Column(LargeBinary().with_variant(MEDIUMBLOB(), "mysql", "mariadb"), nullable=False)
