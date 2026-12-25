"""Normalized multi-tenant channel, credential, and webhook tracking models."""

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from .models import Record, ref


class Channel(Record):
    __tablename__ = "channels"
    __table_args__ = (
        UniqueConstraint("business_id", "type"),
        UniqueConstraint("business_id", "id"),
        Index("ix_channel_lookup", "type", "external_phone_id"),
    )
    business_id = ref("businesses")
    type = Column(String(24), nullable=False)
    name = Column(String(120), nullable=False, default="")
    external_account_id = Column(String(120), nullable=False, default="")
    external_phone_id = Column(String(120), nullable=False, default="")
    display_identifier = Column(String(120), nullable=False, default="")
    status = Column(String(24), nullable=False, default="unconfigured")
    enabled = Column(Boolean, nullable=False, default=True)
    config = Column(JSON, nullable=False, default=dict)


class ChannelCredential(Record):
    __tablename__ = "channel_credentials"
    __table_args__ = (
        UniqueConstraint("channel_id"),
        ForeignKeyConstraint(
            ["business_id", "channel_id"],
            ["channels.business_id", "channels.id"],
            ondelete="CASCADE",
        ),
    )
    business_id = ref("businesses")
    channel_id = Column(String(36), nullable=False)
    encrypted_access_token = Column(Text, nullable=False, default="")
    encrypted_app_secret = Column(Text, nullable=False, default="")
    token_expires_at = Column(DateTime, nullable=True)
    scopes = Column(JSON, nullable=False, default=list)


class ChannelEvent(Record):
    __tablename__ = "channel_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["business_id", "channel_id"],
            ["channels.business_id", "channels.id"],
            ondelete="CASCADE",
        ),
        Index("ix_channel_event_recent", "channel_id", "created_at"),
    )
    business_id = ref("businesses")
    channel_id = Column(String(36), nullable=False)
    event_type = Column(String(64), nullable=False)
    external_id = Column(String(191), nullable=False, default="")
    status = Column(String(24), nullable=False, default="ok")
    detail = Column(String(500), nullable=False, default="")
    payload = Column(JSON, nullable=False, default=dict)


class WebhookEvent(Record):
    __tablename__ = "webhook_events"
    provider = Column(String(24), nullable=False, index=True)
    event_key = Column(String(191), nullable=False, unique=True)
    business_id = Column(
        String(36),
        ForeignKey("businesses.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status = Column(String(24), nullable=False, default="processed")
    error = Column(Text, nullable=False, default="")
    payload = Column(JSON, nullable=False, default=dict)
