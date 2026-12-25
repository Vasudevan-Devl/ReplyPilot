from sqlalchemy import (
    Column,
    String,
    JSON,
    DateTime,
    Boolean,
    ForeignKeyConstraint,
    UniqueConstraint,
)
from .models import Record, ref


class Assistant(Record):
    __tablename__ = "ai_assistants"
    __table_args__ = (UniqueConstraint("business_id"),)
    business_id = ref("businesses")
    config = Column(JSON, nullable=False)


class Conversation(Record):
    __tablename__ = "ai_sessions"
    __table_args__ = (UniqueConstraint("business_id", "id"),)
    business_id = ref("businesses")
    user_id = ref("users")
    history = Column(JSON, nullable=False, default=list)
    expires = Column(DateTime, index=True, nullable=False)


class Usage(Record):
    __tablename__ = "ai_usage_logs"
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        ForeignKeyConstraint(
            ["business_id", "session_id"],
            ["ai_sessions.business_id", "ai_sessions.id"],
            ondelete="CASCADE",
        ),
    )
    business_id = ref("businesses")
    session_id = Column(String(36), nullable=True)
    outcome = Column(String(48), nullable=False)
    calls = Column(JSON, nullable=False)


class Feedback(Record):
    __tablename__ = "ai_feedback"
    __table_args__ = (
        UniqueConstraint("usage_id", "user_id"),
        ForeignKeyConstraint(
            ["business_id", "usage_id"],
            ["ai_usage_logs.business_id", "ai_usage_logs.id"],
            ondelete="CASCADE",
        ),
    )
    business_id = ref("businesses")
    usage_id = Column(String(36), nullable=False)
    user_id = ref("users")
    helpful = Column(Boolean, nullable=False)
