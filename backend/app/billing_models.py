"""Subscription plans, business subscriptions, payment transactions, and monthly usage records."""

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    UniqueConstraint,
)
from .models import Record, ref


class Plan(Record):
    __tablename__ = "plans"
    code = Column(String(32), unique=True, nullable=False)
    name = Column(String(80), nullable=False)
    description = Column(String(300), nullable=False, default="")
    price_inr_paise = Column(Integer, nullable=False, default=0)
    currency = Column(String(8), nullable=False, default="INR")
    interval = Column(String(16), nullable=False, default="monthly")
    max_businesses = Column(Integer, nullable=False, default=1)
    max_chatbots = Column(Integer, nullable=False, default=1)
    monthly_ai_replies = Column(Integer, nullable=False, default=50)
    features = Column(JSON, nullable=False, default=dict)
    active = Column(Boolean, nullable=False, default=True)
    sort_order = Column(Integer, nullable=False, default=0)


class Subscription(Record):
    __tablename__ = "subscriptions"
    __table_args__ = (UniqueConstraint("business_id"),)
    business_id = ref("businesses")
    plan_id = Column(String(36), ForeignKey("plans.id"), nullable=False, index=True)
    status = Column(String(24), nullable=False, default="active")
    provider = Column(String(24), nullable=False, default="free")
    external_subscription_id = Column(String(120), nullable=True)
    current_period_start = Column(DateTime, nullable=False)
    current_period_end = Column(DateTime, nullable=False)
    grace_until = Column(DateTime, nullable=True)
    cancel_at_period_end = Column(Boolean, nullable=False, default=False)
    pending_plan_id = Column(String(36), nullable=True)


class PaymentTransaction(Record):
    __tablename__ = "payment_transactions"
    business_id = ref("businesses")
    subscription_id = Column(
        String(36), ForeignKey("subscriptions.id", ondelete="SET NULL"), nullable=True
    )
    plan_id = Column(String(36), ForeignKey("plans.id"), nullable=False)
    provider = Column(String(24), nullable=False)
    order_id = Column(String(120), unique=True, nullable=False)
    payment_id = Column(String(120), nullable=True)
    amount_paise = Column(Integer, nullable=False)
    currency = Column(String(8), nullable=False, default="INR")
    status = Column(String(24), nullable=False, default="created")
    refund_id = Column(String(120), nullable=True)
    refund_amount_paise = Column(Integer, nullable=True)
    refunded_at = Column(DateTime, nullable=True)
    raw_payload = Column(JSON, nullable=False, default=dict)


class UsageRecord(Record):
    __tablename__ = "usage_records"
    __table_args__ = (UniqueConstraint("business_id", "period_month"),)
    business_id = ref("businesses")
    period_month = Column(String(7), nullable=False)
    ai_replies = Column(Integer, nullable=False, default=0)
    messages_sent = Column(Integer, nullable=False, default=0)
