"""Subscription plans, business subscriptions, payment transactions, and monthly usage records."""

from datetime import datetime
from typing import Any
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column
from .models import Record, ref


class Plan(Record):
    __tablename__ = "plans"
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    price_inr_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    interval: Mapped[str] = mapped_column(String(16), nullable=False, default="monthly")
    max_businesses: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    max_chatbots: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    monthly_ai_replies: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    features: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class Subscription(Record):
    __tablename__ = "subscriptions"
    __table_args__ = (UniqueConstraint("business_id"),)
    business_id: Mapped[str] = ref("businesses")
    plan_id: Mapped[str] = mapped_column(String(36), ForeignKey("plans.id"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    provider: Mapped[str] = mapped_column(String(24), nullable=False, default="free")
    external_subscription_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    current_period_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    current_period_end: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    grace_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    pending_plan_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class PaymentTransaction(Record):
    __tablename__ = "payment_transactions"
    business_id: Mapped[str] = ref("businesses")
    subscription_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("subscriptions.id", ondelete="SET NULL"), nullable=True
    )
    plan_id: Mapped[str] = mapped_column(String(36), ForeignKey("plans.id"), nullable=False)
    provider: Mapped[str] = mapped_column(String(24), nullable=False)
    order_id: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    payment_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="INR")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="created")
    refund_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    refund_amount_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    raw_payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)


class UsageRecord(Record):
    __tablename__ = "usage_records"
    __table_args__ = (UniqueConstraint("business_id", "period_month"),)
    business_id: Mapped[str] = ref("businesses")
    period_month: Mapped[str] = mapped_column(String(7), nullable=False)
    ai_replies: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    messages_sent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
