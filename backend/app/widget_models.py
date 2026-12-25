from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKeyConstraint,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Integer,
)
from .models import Record, ref


class Widget(Record):
    __tablename__ = "website_widgets"
    __table_args__ = (
        UniqueConstraint("business_id"),
        UniqueConstraint("business_id", "id"),
    )
    business_id = ref("businesses")
    config = Column(JSON, nullable=False)
    avatar_id = Column(String(48), nullable=False, server_default="nova", default="nova")
    avatar_settings = Column(JSON, nullable=True)
    verified = Column(JSON, nullable=False, default=list)
    seen = Column(JSON, nullable=False, default=dict)


class Thread(Record):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        UniqueConstraint(
            "business_id",
            "channel",
            "external_thread_id",
            name="uq_conversations_channel_thread",
        ),
        ForeignKeyConstraint(
            ["business_id", "widget_id"],
            ["website_widgets.business_id", "website_widgets.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["business_id", "channel_id"],
            ["channels.business_id", "channels.id"],
            ondelete="CASCADE",
            name="fk_conversations_channel",
        ),
    )
    business_id = ref("businesses")
    widget_id = Column(String(36), nullable=True)
    channel_id = Column(String(36), nullable=True)
    external_thread_id = Column(String(191), nullable=True)
    origin = Column(String(300), nullable=False, default="")
    token_hash = Column(String(64), nullable=True, unique=True)
    channel = Column(String(24), default="website", nullable=False)
    contact = Column(String(254))
    handoff = Column(Boolean, default=False, nullable=False)
    history = Column(JSON, default=list, nullable=False)
    expires = Column(DateTime, nullable=False)
    last_customer_at = Column(DateTime, nullable=True)
    sequence = Column(Integer, nullable=False, default=0)
    pending = Column(String(36))
    closed = Column(Boolean, nullable=False, server_default="0")
    priority = Column(Boolean, nullable=False, server_default="0")
    tags = Column(String(240),nullable=False,server_default="")


class Message(Record):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("conversation_id", "position"),
        UniqueConstraint("conversation_id", "request_id"),
        ForeignKeyConstraint(
            ["business_id", "conversation_id"],
            ["conversations.business_id", "conversations.id"],
            ondelete="CASCADE",
        ),
    )
    business_id = ref("businesses")
    conversation_id = Column(String(36), nullable=False)
    position = Column(Integer, nullable=False)
    request_id = Column(String(36))
    sender = Column(String(16), nullable=False)
    content = Column(Text, nullable=False)
    helpful = Column(Boolean)
    usage_id = Column(String(36))
    author=Column(String(100))
    external_message_id = Column(String(191), nullable=True, index=True)
    delivery_status = Column(String(24), nullable=True)
    status_error = Column(String(300), nullable=True)
    media_type = Column(String(32), nullable=True)
    media_id = Column(String(120), nullable=True)
