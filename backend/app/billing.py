"""Configurable subscription plans, Razorpay/Cashfree checkout & webhook verification, and usage enforcement."""

from datetime import timedelta
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid4
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, or_
from sqlalchemy.exc import IntegrityError
from . import notifications
from .auth import auth, dbdep
from .billing_models import PaymentTransaction, Plan, Subscription, UsageRecord
from .channel_models import WebhookEvent
from .businesses import require, tenant
from .config import settings
from .database import Session
from .integrations import payments
from .models import Audit, Business, User, now

router = APIRouter(prefix="/billing")

DEFAULT_PLANS = [
    {
        "code": "free",
        "name": "Free",
        "description": "1 business, 1 chatbot, 50 AI replies/month, website widget, and basic analytics.",
        "price_inr_paise": 0,
        "max_businesses": 1,
        "max_chatbots": 1,
        "monthly_ai_replies": 50,
        "features": {
            "website": True,
            "whatsapp": False,
            "instagram": False,
            "team": False,
            "advanced_analytics": False,
            "custom_branding": False,
        },
        "sort_order": 1,
    },
    {
        "code": "growth",
        "name": "Growth",
        "description": "Up to 3 businesses/chatbots, 1,000 AI replies/month, website widget, basic WhatsApp support, and lead capture.",
        "price_inr_paise": 49900,
        "max_businesses": 3,
        "max_chatbots": 3,
        "monthly_ai_replies": 1000,
        "features": {
            "website": True,
            "whatsapp": True,
            "instagram": False,
            "team": False,
            "advanced_analytics": False,
            "custom_branding": False,
        },
        "sort_order": 2,
    },
    {
        "code": "business",
        "name": "Business",
        "description": "Up to 6 businesses/chatbots, 5,000 AI replies/month, Website + WhatsApp + Instagram, human takeover, team & analytics.",
        "price_inr_paise": 149900,
        "max_businesses": 6,
        "max_chatbots": 6,
        "monthly_ai_replies": 5000,
        "features": {
            "website": True,
            "whatsapp": True,
            "instagram": True,
            "team": True,
            "advanced_analytics": True,
            "custom_branding": False,
        },
        "sort_order": 3,
    },
    {
        "code": "agency",
        "name": "Agency",
        "description": "Up to 10 client businesses/chatbots, 10,000 AI replies/month, custom branding, team, and advanced analytics.",
        "price_inr_paise": 249900,
        "max_businesses": 10,
        "max_chatbots": 10,
        "monthly_ai_replies": 10000,
        "features": {
            "website": True,
            "whatsapp": True,
            "instagram": True,
            "team": True,
            "advanced_analytics": True,
            "custom_branding": True,
        },
        "sort_order": 4,
    },
]


def _stamp(dt):
    return dt.isoformat() + "Z" if dt else None


def _month_key() -> str:
    return now().strftime("%Y-%m")


def _create_once(db, model, keys, **values):
    """Concurrent first use in MariaDB must return the same row to both callers."""
    if db.get_bind().dialect.name in {"mysql", "mariadb"}:
        from sqlalchemy.dialects.mysql import insert

        db.execute(
            insert(model).values(**keys, **values).on_duplicate_key_update(id=model.id)
        )
        return db.scalar(select(model).filter_by(**keys).with_for_update())
    row = model(**keys, **values)
    db.add(row)
    db.flush()
    return row


def ensure_default_plans(db) -> list[Plan]:
    existing = {p.code: p for p in db.scalars(select(Plan))}
    for spec in DEFAULT_PLANS:
        if spec["code"] not in existing:
            values = spec.copy()
            code = values.pop("code")
            existing[code] = _create_once(db, Plan, {"code": code}, **values)
    return sorted(existing.values(), key=lambda x: x.sort_order)


def ensure_subscription(
    db, business_id: str, *, lock=False
) -> tuple[Subscription, Plan]:
    plans = ensure_default_plans(db)
    query = select(Subscription).filter_by(business_id=business_id)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    sub = db.scalar(query)
    if not sub:
        free = next(p for p in plans if p.code == "free")
        sub = _create_once(
            db,
            Subscription,
            {"business_id": business_id},
            plan_id=free.id,
            status="active",
            provider="free",
            current_period_start=now(),
            current_period_end=now() + timedelta(days=30),
        )
    plan = db.get(Plan, sub.plan_id)
    # Refresh rolling free period or enforce expiry/grace period
    if plan.price_inr_paise == 0 and sub.current_period_end <= now():
        sub.current_period_start = now()
        sub.current_period_end = now() + timedelta(days=30)
        sub.status = "active"
    elif plan.price_inr_paise > 0 and sub.current_period_end <= now():
        if sub.cancel_at_period_end or sub.status == "cancel_at_period_end":
            target = (
                db.get(Plan, sub.pending_plan_id) if sub.pending_plan_id else None
            ) or next((p for p in plans if p.code == "free"), plans[0])
            sub.plan_id = target.id
            if target.price_inr_paise == 0:
                sub.provider = "free"
            sub.status = "active"
            sub.cancel_at_period_end = False
            sub.pending_plan_id = None
            sub.grace_until = None
            sub.current_period_start = now()
            sub.current_period_end = now() + timedelta(days=30)
            plan = target
            db.add(
                Audit(
                    actor=None,
                    business_id=business_id,
                    action="billing.downgrade.completed",
                )
            )
            notifications.push(
                db,
                business_id,
                "subscription_expiry",
                f"Switched to {target.name} plan",
                f"Your paid billing period ended and your workspace moved to the {target.name} plan.",
                link="#billing",
            )
        elif sub.status in {"active", "grace", "past_due"}:
            sub.grace_until = sub.current_period_end + timedelta(days=3)
            status = "expired" if now() >= sub.grace_until else "grace"
            if status != sub.status:
                sub.status = status
                expired = status == "expired"
                notifications.push(
                    db,
                    business_id,
                    "subscription_expiry",
                    (
                        "Subscription expired"
                        if expired
                        else "Subscription renewal needed"
                    ),
                    (
                        "Renew or switch to the Free plan to restore AI replies."
                        if expired
                        else "Your billing period ended. You are in a 3-day grace period."
                    ),
                    link="#billing",
                )
    return sub, plan


def has_feature(db, business_id, feature):
    sub, plan = ensure_subscription(db, business_id)
    if sub.status in {"expired", "cancelled"}:
        # Preserve basic website access and human handoff when paid AI expires.
        plan = next(p for p in ensure_default_plans(db) if p.code == "free")
    return bool((plan.features or {}).get(feature))


def require_feature(db, business_id, feature):
    if not has_feature(db, business_id, feature):
        label = feature.replace("_", " ").title()
        raise HTTPException(403, f"{label} requires an eligible plan. See Billing.")


def get_usage(db, business_id: str, *, lock=False) -> UsageRecord:
    keys = dict(business_id=business_id, period_month=_month_key())
    query = select(UsageRecord).filter_by(**keys)
    if lock:
        query = query.with_for_update().execution_options(populate_existing=True)
    return db.scalar(query) or _create_once(
        db, UsageRecord, keys, ai_replies=0, messages_sent=0
    )


def check_ai_quota(
    db, business_id: str, *, lock=False, channel=None
) -> tuple[bool, str]:
    # Final check under a current-read lock after generation, held through delivery and accounting.
    sub, plan = ensure_subscription(db, business_id, lock=lock)
    if channel and not (plan.features or {}).get(channel):
        return False, "Channel unavailable on this plan."
    if sub.status in ("expired", "cancelled"):
        return False, "Subscription expired. Please renew your plan."
    usage = get_usage(db, business_id, lock=lock)
    if usage.ai_replies >= plan.monthly_ai_replies:
        return (
            False,
            f"Monthly AI reply limit ({plan.monthly_ai_replies}) reached for the {plan.name} plan.",
        )
    return True, ""


def record_ai_reply_usage(db, business_id: str):
    _, plan = ensure_subscription(db, business_id, lock=True)
    usage = get_usage(db, business_id, lock=True)
    usage.ai_replies += 1
    usage.messages_sent += 1
    if usage.ai_replies == plan.monthly_ai_replies:
        notifications.push(
            db,
            business_id,
            "usage_limit",
            "Monthly AI reply limit reached",
            f"Used {usage.ai_replies} of {plan.monthly_ai_replies} replies on {plan.name}.",
            link="#billing",
        )


def _plan_view(p: Plan) -> dict:
    return {
        "id": p.id,
        "code": p.code,
        "name": p.name,
        "description": p.description,
        "price_inr": round(p.price_inr_paise / 100, 2),
        "price_inr_paise": p.price_inr_paise,
        "currency": p.currency,
        "interval": p.interval,
        "max_businesses": p.max_businesses,
        "max_chatbots": p.max_chatbots,
        "monthly_ai_replies": p.monthly_ai_replies,
        "features": p.features or {},
        "active": p.active,
    }


@router.get("/plans")
def list_plans(db=dbdep):
    plans = [p for p in ensure_default_plans(db) if p.active]
    db.commit()
    return [_plan_view(p) for p in plans]


@router.get("/subscription")
def get_subscription(ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner")
    sub, plan = ensure_subscription(db, b.id)
    pending_plan = db.get(Plan, sub.pending_plan_id) if sub.pending_plan_id else None
    usage = get_usage(db, b.id)
    txs = db.scalars(
        select(PaymentTransaction)
        .filter_by(business_id=b.id)
        .order_by(PaymentTransaction.created_at.desc())
        .limit(20)
    ).all()
    db.commit()
    return {
        "gateway_configured": bool(payments.configured_provider()),
        "gateway_provider": payments.configured_provider() or None,
        "subscription": {
            "id": sub.id,
            "status": sub.status,
            "provider": sub.provider,
            "cancel_at_period_end": sub.cancel_at_period_end,
            "pending_plan": _plan_view(pending_plan) if pending_plan else None,
            "current_period_start": _stamp(sub.current_period_start),
            "current_period_end": _stamp(sub.current_period_end),
            "grace_until": _stamp(sub.grace_until),
            "plan": _plan_view(plan),
        },
        "usage": {
            "period_month": usage.period_month,
            "ai_replies": usage.ai_replies,
            "limit": plan.monthly_ai_replies,
            "messages_sent": usage.messages_sent,
        },
        "transactions": [
            {
                "id": t.id,
                "provider": t.provider,
                "order_id": t.order_id,
                "payment_id": t.payment_id,
                "amount_inr": round(t.amount_paise / 100, 2),
                "currency": t.currency,
                "status": t.status,
                "created_at": _stamp(t.created_at),
            }
            for t in txs
        ],
    }


class CheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    plan_code: str = Field(min_length=1, max_length=32)
    provider: str = Field(default="", max_length=24)
    customer_phone: str = Field(default="", max_length=10)


@router.post("/checkout")
def checkout(data: CheckoutRequest, ctx=Depends(tenant), user: User = auth, db=dbdep):
    b, m = ctx
    require(m, "owner")
    ensure_default_plans(db)
    target_plan = db.scalar(
        select(Plan).filter_by(code=data.plan_code.lower(), active=True)
    )
    if not target_plan:
        raise HTTPException(404, "Selected plan is unavailable.")
    sub, current_plan = ensure_subscription(db, b.id, lock=True)

    if target_plan.price_inr_paise == 0:
        if (
            current_plan.price_inr_paise > 0
            and sub.current_period_end > now()
            and sub.status != "expired"
        ):
            raise HTTPException(
                409,
                f"Your {current_plan.name} plan is active until {sub.current_period_end.strftime('%d %b %Y')}. Use 'Downgrade to Free' to schedule a downgrade at the end of your billing period.",
            )
        sub.plan_id = target_plan.id
        sub.provider = "free"
        sub.status = "active"
        sub.cancel_at_period_end = False
        sub.pending_plan_id = None
        sub.grace_until = None
        sub.current_period_start = now()
        sub.current_period_end = now() + timedelta(days=30)
        db.add(Audit(actor=m.user_id, business_id=b.id, action="billing.plan.free"))
        db.commit()
        return {"activated": True, "plan": _plan_view(target_plan)}

    if (
        sub.plan_id == target_plan.id
        and sub.status in {"active", "cancel_at_period_end"}
        and sub.current_period_end > now() + timedelta(days=3)
    ):
        raise HTTPException(
            409,
            f"Your {target_plan.name} subscription is already active until {sub.current_period_end.strftime('%d %b %Y')}.",
        )

    provider = data.provider or payments.configured_provider()
    if not provider:
        raise HTTPException(
            409,
            "Payment gateway is not configured. Set RAZORPAY_KEY_ID/RAZORPAY_KEY_SECRET or CASHFREE_APP_ID/CASHFREE_SECRET_KEY in backend/.env.",
        )

    receipt = f"rp_{uuid4().hex[:24]}"
    try:
        order = payments.create_order(
            provider=provider,
            amount_paise=target_plan.price_inr_paise,
            currency=target_plan.currency,
            receipt=receipt,
            notes={"business_id": b.id, "plan_code": target_plan.code},
            customer_id=user.id,
            customer_email=user.email,
            customer_phone=data.customer_phone,
        )
    except payments.PaymentError as exc:
        raise HTTPException(exc.status, exc.detail) from None

    if (
        order["provider"] != provider
        or order["currency"] != target_plan.currency
        or order["amount_paise"] != target_plan.price_inr_paise
    ):
        raise HTTPException(502, "Gateway order does not match the requested plan.")
    tx = PaymentTransaction(
        business_id=b.id,
        subscription_id=sub.id,
        plan_id=target_plan.id,
        provider=order["provider"],
        order_id=order["order_id"],
        amount_paise=order["amount_paise"],
        currency=order["currency"],
        status="created",
        raw_payload={"plan_code": target_plan.code},
    )
    db.add(tx)
    if current_plan.price_inr_paise == 0 or sub.status == "expired":
        sub.status = "pending_payment"
    db.add(Audit(actor=m.user_id, business_id=b.id, action="billing.checkout.created"))
    db.commit()
    return order | {"activated": False, "transaction_id": tx.id}


class VerifyPayment(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    order_id: str = Field(min_length=3, max_length=120)
    payment_id: str = Field(min_length=3, max_length=120)
    signature: str = Field(min_length=8, max_length=300)


@router.post("/verify")
def verify_payment(data: VerifyPayment, ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner")
    tx = db.scalar(
        select(PaymentTransaction)
        .filter_by(business_id=b.id, order_id=data.order_id)
        .with_for_update()
    )
    if not tx:
        raise HTTPException(404, "Payment order not found.")
    if tx.provider != "razorpay":
        raise HTTPException(
            422, "Signature verification here applies to Razorpay checkout."
        )
    if not payments.verify_razorpay_checkout(
        data.order_id, data.payment_id, data.signature
    ):
        raise HTTPException(403, "Invalid payment signature.")
    if tx.status != "paid":
        try:
            entity = payments.fetch_razorpay_payment(data.payment_id)
        except payments.PaymentError as exc:
            raise HTTPException(exc.status, exc.detail) from None
        _validate_capture(tx, data.payment_id, entity)
        _activate_paid_transaction(
            db, tx, data.payment_id, {"verified_via": "checkout"}
        )
    db.commit()
    return {"ok": True, "status": tx.status}


def _validate_capture(tx, payment_id, entity):
    if (
        not payment_id
        or entity.get("id") != payment_id
        or entity.get("order_id") != tx.order_id
    ):
        raise HTTPException(422, "Payment identity does not match the order.")
    if entity.get("status") != "captured" or entity.get("captured") is not True:
        raise HTTPException(
            409, "Payment capture is pending. Check billing again shortly."
        )
    if entity.get("amount") != tx.amount_paise or entity.get("currency") != tx.currency:
        raise HTTPException(422, "Payment amount or currency does not match the order.")


def _validate_cashfree(tx, payment_id, data):
    payment, order = data.get("payment") or {}, data.get("order") or {}
    try:
        matches = all(
            Decimal(str(obj.get(prefix + "_amount"))) == Decimal(tx.amount_paise) / 100
            and obj.get(prefix + "_currency") == tx.currency
            for obj, prefix in ((payment, "payment"), (order, "order"))
        )
    except InvalidOperation:
        matches = False
    if not payment_id or payment.get("payment_status") != "SUCCESS" or not matches:
        raise HTTPException(422, "Cashfree payment does not match the order.")


def _activate_paid_transaction(db, tx: PaymentTransaction, payment_id: str, raw: dict):
    if tx.status == "paid":
        return
    tx.status = "paid"
    tx.payment_id = payment_id
    tx.raw_payload = raw
    sub = db.scalar(
        select(Subscription).filter_by(business_id=tx.business_id).with_for_update()
    )
    if sub:
        sub.plan_id = tx.plan_id
        sub.provider = tx.provider
        sub.status = "active"
        sub.cancel_at_period_end = False
        sub.pending_plan_id = None
        sub.grace_until = None
        sub.current_period_start = now()
        sub.current_period_end = now() + timedelta(days=30)
    db.add(Audit(actor=None, business_id=tx.business_id, action="billing.payment.paid"))


def _fail_transaction(db, tx: PaymentTransaction, payment_id: str, raw: dict):
    if tx.status == "paid":
        return
    tx.status = "failed"
    if payment_id:
        tx.payment_id = payment_id
    tx.raw_payload = raw
    sub = db.scalar(
        select(Subscription).filter_by(business_id=tx.business_id).with_for_update()
    )
    if sub:
        if sub.provider != "free" and sub.status in {"active", "cancel_at_period_end"}:
            sub.status = "past_due"
            sub.grace_until = sub.current_period_end + timedelta(days=3)
        elif sub.provider == "free" and sub.status == "pending_payment":
            sub.status = "active"
    notifications.push(
        db,
        tx.business_id,
        "subscription_expiry",
        "Subscription payment failed",
        "Your latest subscription payment failed. Update billing to avoid interruption.",
        link="#billing",
    )
    db.add(
        Audit(actor=None, business_id=tx.business_id, action="billing.payment.failed")
    )


class DowngradeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: bool = False


def _schedule_free_downgrade(db, sub: Subscription, plan: Plan, actor_id: str | None, action: str) -> dict:
    plans = ensure_default_plans(db)
    free_plan = next((p for p in plans if p.code == "free"), plans[0])
    if plan.price_inr_paise == 0:
        raise HTTPException(409, "Free plan does not have a paid subscription to downgrade.")
    if sub.current_period_end <= now() or sub.status == "expired":
        sub.plan_id = free_plan.id
        sub.provider = "free"
        sub.status = "active"
        sub.cancel_at_period_end = False
        sub.pending_plan_id = None
        sub.grace_until = None
        sub.current_period_start = now()
        sub.current_period_end = now() + timedelta(days=30)
        db.add(Audit(actor=actor_id, business_id=sub.business_id, action="billing.downgrade.completed"))
        db.commit()
        return {
            "ok": True,
            "scheduled": False,
            "status": "active",
            "cancel_at_period_end": False,
            "effective_at": _stamp(sub.current_period_start),
        }
    already_scheduled = bool(
        sub.cancel_at_period_end and sub.pending_plan_id == free_plan.id and sub.status == "cancel_at_period_end"
    )
    if not already_scheduled:
        sub.cancel_at_period_end = True
        sub.pending_plan_id = free_plan.id
        sub.status = "cancel_at_period_end"
        db.add(Audit(actor=actor_id, business_id=sub.business_id, action=action))
        notifications.push(
            db,
            sub.business_id,
            "subscription_expiry",
            "Downgrade to Free scheduled",
            f"Your {plan.name} plan remains active until {sub.current_period_end.strftime('%d %b %Y')}. Free starts afterward.",
            link="#billing",
        )
    db.commit()
    return {
        "ok": True,
        "scheduled": True,
        "status": sub.status,
        "cancel_at_period_end": True,
        "effective_at": _stamp(sub.current_period_end),
    }


@router.post("/downgrade")
def downgrade_to_free(data: DowngradeRequest, ctx=Depends(tenant), db=dbdep):
    if not data.confirm:
        raise HTTPException(422, "Explicit confirmation is required to schedule a downgrade.")
    b, m = ctx
    require(m, "owner")
    sub, plan = ensure_subscription(db, b.id, lock=True)
    return _schedule_free_downgrade(db, sub, plan, m.user_id, "billing.downgrade.scheduled")


@router.post("/cancel-downgrade")
def cancel_scheduled_downgrade(ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner")
    sub, plan = ensure_subscription(db, b.id, lock=True)
    if plan.price_inr_paise == 0 or not sub.cancel_at_period_end:
        return {"ok": True, "status": sub.status, "cancel_at_period_end": False}
    sub.cancel_at_period_end = False
    sub.pending_plan_id = None
    if sub.current_period_end > now():
        sub.status = "active"
    db.add(Audit(actor=m.user_id, business_id=b.id, action="billing.downgrade.cancelled"))
    db.commit()
    return {"ok": True, "status": sub.status, "cancel_at_period_end": False}


@router.post("/cancel")
def cancel_subscription(ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner")
    sub, plan = ensure_subscription(db, b.id, lock=True)
    if plan.price_inr_paise == 0:
        raise HTTPException(409, "Free plan does not have a paid renewal to cancel.")
    return _schedule_free_downgrade(db, sub, plan, m.user_id, "billing.cancelled")


def process_scheduled_downgrades(db=None) -> int:
    """Execute due scheduled downgrades idempotently once paid periods have ended."""
    own_session = db is None
    session = db or Session()
    processed = 0
    try:
        due_ids = session.scalars(
            select(Subscription.business_id).where(
                or_(
                    Subscription.cancel_at_period_end.is_(True),
                    Subscription.status == "cancel_at_period_end",
                ),
                Subscription.current_period_end <= now(),
            )
        ).all()
        for bid in due_ids:
            sub = session.scalar(
                select(Subscription)
                .filter_by(business_id=bid)
                .with_for_update(skip_locked=True)
            )
            if not sub or not (sub.cancel_at_period_end or sub.status == "cancel_at_period_end"):
                continue
            if sub.current_period_end > now():
                continue
            plan = session.get(Plan, sub.plan_id)
            if not plan or plan.price_inr_paise == 0:
                sub.cancel_at_period_end = False
                sub.pending_plan_id = None
                continue
            ensure_subscription(session, bid, lock=True)
            processed += 1
        if own_session:
            session.commit()
        else:
            session.flush()
    finally:
        if own_session:
            session.close()
    return processed


def reconcile_subscriptions(db=None) -> dict[str, int]:
    """Daily reconciliation job: process scheduled downgrades and expire overdue paid periods."""
    own_session = db is None
    session = db or Session()
    downgraded = 0
    reconciled_overdue = 0
    try:
        downgraded = process_scheduled_downgrades(session)
        overdue_ids = session.scalars(
            select(Subscription.business_id)
            .join(Plan, Subscription.plan_id == Plan.id)
            .where(
                Plan.price_inr_paise > 0,
                Subscription.current_period_end <= now(),
                Subscription.status.in_(["active", "grace", "past_due"]),
            )
        ).all()
        for bid in overdue_ids:
            sub = session.scalar(
                select(Subscription)
                .filter_by(business_id=bid)
                .with_for_update(skip_locked=True)
            )
            if not sub or sub.current_period_end > now():
                continue
            ensure_subscription(session, bid, lock=True)
            reconciled_overdue += 1
        if own_session:
            session.commit()
        else:
            session.flush()
    finally:
        if own_session:
            session.close()
    return {"downgraded": downgraded, "reconciled_overdue": reconciled_overdue}


@router.get("/invoices/{tx_id}")
def get_invoice(tx_id: UUID, ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner")
    tx = db.scalar(
        select(PaymentTransaction).filter_by(business_id=b.id, id=str(tx_id))
    )
    if not tx:
        raise HTTPException(404, "Invoice not found.")
    plan = db.get(Plan, tx.plan_id)
    sub = db.get(Subscription, tx.subscription_id) if tx.subscription_id else None
    owner = db.get(User, m.user_id) if m and m.user_id else None
    profile = b.profile if isinstance(b.profile, dict) else {}
    raw = tx.raw_payload if isinstance(tx.raw_payload, dict) else {}
    payload_entity = (
        raw.get("payload", {}).get("payment", {}).get("entity")
        if isinstance(raw.get("payload"), dict)
        else None
    )
    if not isinstance(payload_entity, dict):
        payload_entity = raw.get("entity") if isinstance(raw.get("entity"), dict) else {}

    raw_method = payload_entity.get("method") or raw.get("method")
    method_labels = {
        "upi": "UPI",
        "card": "Card",
        "netbanking": "NetBanking",
        "wallet": "Wallet",
        "emi": "EMI",
    }
    payment_method = (
        method_labels.get(str(raw_method).lower(), str(raw_method).upper())
        if raw_method
        else None
    )

    tax_paise = raw.get("tax_paise") if isinstance(raw.get("tax_paise"), int) else 0
    discount_paise = (
        raw.get("discount_paise") if isinstance(raw.get("discount_paise"), int) else 0
    )
    gstin = profile.get("gstin") or None
    amount_inr = round(tx.amount_paise / 100, 2)
    tax_inr = round(tax_paise / 100, 2) if tax_paise > 0 else None
    discount_inr = round(discount_paise / 100, 2) if discount_paise > 0 else None
    subtotal_inr = round(
        (tx.amount_paise - max(0, tax_paise) + max(0, discount_paise)) / 100, 2
    )

    status_map = {
        "paid": "PAID",
        "created": "PENDING",
        "failed": "FAILED",
        "refunded": "REFUNDED",
    }
    status_label = status_map.get(tx.status, (tx.status or "PENDING").upper())
    invoice_title = "TAX INVOICE" if (tax_inr or gstin) else "INVOICE"

    period_start = (
        sub.current_period_start
        if sub and sub.current_period_start and sub.plan_id == tx.plan_id
        else None
    )
    period_end = (
        sub.current_period_end
        if sub and sub.current_period_end and sub.plan_id == tx.plan_id
        else None
    )
    billing_period = (
        f"{period_start.strftime('%d %b %Y')} - {period_end.strftime('%d %b %Y')}"
        if period_start and period_end
        else "Monthly subscription"
    )
    address_parts = [
        str(profile.get("address")).strip() if profile.get("address") else "",
        str(profile.get("country")).strip() if profile.get("country") else "",
    ]
    customer_address = ", ".join([p for p in address_parts if p]) or None

    return {
        "invoice_number": "RP-" + tx.id[:8].upper(),
        "invoice_title": invoice_title,
        "business_name": b.name,
        "plan_name": plan.name if plan else "Plan",
        "provider": tx.provider,
        "order_id": tx.order_id,
        "payment_id": tx.payment_id,
        "payment_method": payment_method,
        "amount_inr": amount_inr,
        "subtotal_inr": subtotal_inr,
        "discount_inr": discount_inr,
        "tax_inr": tax_inr,
        "total_inr": amount_inr,
        "currency": tx.currency or "INR",
        "status": tx.status,
        "status_label": status_label,
        "issued_at": _stamp(tx.created_at),
        "due_at": None,
        "paid_at": _stamp(tx.updated_at) if tx.status == "paid" else None,
        "billing_period_start": _stamp(period_start) if period_start else None,
        "billing_period_end": _stamp(period_end) if period_end else None,
        "issuer": {
            "name": "ReplyPilot",
            "tagline": "Your Business. Your Knowledge. Your AI.",
            "email": settings.smtp_from or None,
            "website": settings.origin or None,
        },
        "customer": {
            "name": b.name,
            "email": profile.get("contact_email") or (owner.email if owner else None),
            "phone": profile.get("contact_phone") or None,
            "address": customer_address,
            "gstin": gstin,
        },
        "items": [
            {
                "description": f"ReplyPilot {plan.name if plan else 'Subscription'} Plan",
                "plan": plan.name if plan else "Plan",
                "billing_period": billing_period,
                "quantity": 1,
                "unit_price_inr": subtotal_inr,
                "amount_inr": subtotal_inr,
            }
        ],
    }


@router.post("/webhook")
async def billing_webhook(request: Request, db=dbdep):
    raw_body = await request.body()
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload.") from None

    rzp_sig = request.headers.get("x-razorpay-signature")
    cf_sig = request.headers.get("x-webhook-signature")
    cf_ts = request.headers.get("x-webhook-timestamp")
    entity: dict = {}
    data: dict = {}

    if rzp_sig is not None:
        provider = "razorpay"
        if not payments.verify_razorpay_webhook(raw_body, rzp_sig):
            db.add(
                WebhookEvent(
                    provider="billing",
                    event_key=f"bill:sigfail:{uuid4().hex}",
                    status="failed",
                    error="Invalid Razorpay webhook signature",
                    payload={"event": str(payload.get("event") or "")},
                )
            )
            db.commit()
            raise HTTPException(403, "Invalid Razorpay webhook signature.")
        event = str(payload.get("event") or "")
        entity = ((payload.get("payload") or {}).get("payment") or {}).get(
            "entity"
        ) or {}
        order_id = str(entity.get("order_id") or "")
        payment_id = str(entity.get("id") or "")
        event_key = f"bill:rzp:{event}:{payment_id or order_id}"
        success_events = {"payment.captured", "order.paid"}
        fail_events = {"payment.failed"}
    elif cf_sig is not None:
        provider = "cashfree"
        if not payments.verify_cashfree_webhook(raw_body, cf_ts, cf_sig):
            db.add(
                WebhookEvent(
                    provider="billing",
                    event_key=f"bill:sigfail:{uuid4().hex}",
                    status="failed",
                    error="Invalid Cashfree webhook signature",
                    payload={"event": str(payload.get("type") or "")},
                )
            )
            db.commit()
            raise HTTPException(403, "Invalid Cashfree webhook signature.")
        event = str(payload.get("type") or "")
        data = payload.get("data") or {}
        order_id = str((data.get("order") or {}).get("order_id") or "")
        payment_id = str((data.get("payment") or {}).get("cf_payment_id") or "")
        event_key = f"bill:cf:{event}:{payment_id or order_id}"
        success_events = {"PAYMENT_SUCCESS_WEBHOOK"}
        fail_events = {"PAYMENT_FAILED_WEBHOOK"}
    else:
        raise HTTPException(403, "Missing payment webhook signature.")

    if not order_id or not payment_id:
        if event in success_events | fail_events:
            raise HTTPException(422, "Missing payment or order ID.")
        return {"ok": True}

    if db.scalar(select(WebhookEvent.id).filter_by(event_key=event_key)):
        return {"ok": True, "duplicate": True}

    tx = db.scalar(
        select(PaymentTransaction).filter_by(order_id=order_id).with_for_update()
    )
    if not tx and event in success_events | fail_events:
        # A webhook may race order creation. Never deduplicate it before matching an order.
        raise HTTPException(409, "Payment order is not available yet.")
    if tx and tx.provider != provider:
        raise HTTPException(422, "Incorrect payment provider.")
    if tx and event in success_events:
        if provider == "razorpay":
            _validate_capture(tx, payment_id, entity)
        else:
            _validate_cashfree(tx, payment_id, data)
    is_failed_event = event in fail_events
    db.add(
        WebhookEvent(
            provider="billing",
            event_key=event_key,
            business_id=tx.business_id if tx else None,
            status="failed" if is_failed_event else "processed",
            error=f"{provider} {event} for order {order_id}" if is_failed_event else "",
            payload=payload,
        )
    )
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        return {"ok": True, "duplicate": True}

    if tx:
        if event in success_events:
            _activate_paid_transaction(db, tx, payment_id, payload)
        elif event in fail_events:
            _fail_transaction(db, tx, payment_id, payload)
    db.commit()
    return {"ok": True}
