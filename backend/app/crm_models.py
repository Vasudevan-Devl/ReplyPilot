"""CRM, leads, unanswered questions, FAQs, daily analytics, and notifications models."""

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from .models import Record, ref


class Lead(Record):
    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("business_id", "id"),
        Index("ix_leads_biz_status", "business_id", "status"),
    )
    business_id = ref("businesses")
    conversation_id = Column(
        String(36),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    contact_id = Column(
        String(36), ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True
    )
    assigned_to = Column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    name = Column(String(120), nullable=False, default="")
    email = Column(String(254), nullable=False, default="")
    phone = Column(String(40), nullable=False, default="")
    channel = Column(String(24), nullable=False, default="manual")
    status = Column(String(24), nullable=False, default="new")
    interested_product = Column(String(160), nullable=False, default="")
    interested_service = Column(String(160), nullable=False, default="")
    budget = Column(String(80), nullable=False, default="")
    enquiry_details = Column(Text, nullable=False, default="")
    notes = Column(Text, nullable=False, default="")
    source = Column(String(24), nullable=False, default="manual")


class LeadActivity(Record):
    __tablename__ = "lead_activities"
    __table_args__ = (
        ForeignKeyConstraint(
            ["business_id", "lead_id"],
            ["leads.business_id", "leads.id"],
            ondelete="CASCADE",
            name="fk_lead_activities_lead",
        ),
        Index("ix_lead_activities_lead", "lead_id", "created_at"),
    )
    business_id = ref("businesses")
    lead_id = Column(String(36), nullable=False)
    actor = Column(String(120), nullable=False, default="")
    kind = Column(String(32), nullable=False, default="note")
    detail = Column(Text, nullable=False, default="")


class UnansweredQuestion(Record):
    __tablename__ = "unanswered_questions"
    __table_args__ = (
        Index("ix_unanswered_biz_status", "business_id", "status"),
    )
    business_id = ref("businesses")
    conversation_id = Column(
        String(36),
        ForeignKey("conversations.id", ondelete="SET NULL"),
        nullable=True,
    )
    channel = Column(String(24), nullable=False, default="website")
    question = Column(Text, nullable=False)
    status = Column(String(24), nullable=False, default="open")
    faq_source_id = Column(String(36), nullable=True)
    resolved_answer = Column(Text, nullable=False, default="")


class FAQ(Record):
    __tablename__ = "faqs"
    business_id = ref("businesses")
    source_id = Column(
        String(36),
        ForeignKey("knowledge_sources.id", ondelete="SET NULL"),
        nullable=True,
    )
    question = Column(Text, nullable=False)
    answer = Column(Text, nullable=False)


class AnalyticsDaily(Record):
    __tablename__ = "analytics_daily"
    __table_args__ = (UniqueConstraint("business_id", "day"),)
    business_id = ref("businesses")
    day = Column(Date, nullable=False)
    conversations_count = Column(Integer, nullable=False, default=0)
    messages_count = Column(Integer, nullable=False, default=0)
    ai_replies = Column(Integer, nullable=False, default=0)
    human_replies = Column(Integer, nullable=False, default=0)
    leads_count = Column(Integer, nullable=False, default=0)
    unanswered_count = Column(Integer, nullable=False, default=0)


class Notification(Record):
    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notif_biz_created", "business_id", "created_at"),)
    business_id = ref("businesses")
    user_id = Column(
        String(36),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    kind = Column(String(40), nullable=False)
    title = Column(String(160), nullable=False)
    body = Column(String(500), nullable=False, default="")
    link = Column(String(160), nullable=False, default="")
    read_at = Column(DateTime, nullable=True)


class NotificationPreference(Record):
    __tablename__ = "notification_preferences"
    __table_args__ = (UniqueConstraint("user_id"),)
    user_id = ref("users")
    settings = Column(JSON, nullable=False, default=dict)
