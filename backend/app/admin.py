"""Independent Platform Super Admin operations APIs and tenant-isolated customer support ticket routes."""

from __future__ import annotations

import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import desc, func, or_, select, text

from .admin_auth import client_ip, record_audit, require_admin
from .admin_models import (
    AdminAuditLog,
    Enquiry,
    PlatformAdmin,
    PlatformSetting,
    SupportTicket,
    SupportTicketMessage,
    WorkerHeartbeat,
)
from .ai_models import Usage
from .auth import auth
from .billing import ensure_default_plans
from .billing_models import PaymentTransaction, Plan, Subscription, UsageRecord
from .businesses import tenant
from .channel_models import Channel, ChannelEvent, WebhookEvent
from .config import settings
from .crm_models import Lead
from .database import database
from .inbox_models import Contact
from .integrations import payments as payment_gateway
from .knowledge_models import Source
from .models import Audit, Business, Member, Refresh, User, now
from .widget_models import Message, Thread

dbdep = Depends(database)

router = APIRouter(tags=["Platform Admin & Support"])

DEFAULT_PLATFORM_SETTINGS = {
    "maintenance_mode": {
        "value": {"enabled": False, "banner_message": ""},
        "description": "Enable read-only / maintenance banner across customer dashboard.",
    },
    "allow_public_registration": {
        "value": {"enabled": True},
        "description": "Allow new customer signups on the public website.",
    },
    "support_contact_email": {
        "value": {"email": settings.smtp_from or "support@replypilot.in"},
        "description": "Public support reply-to address shown to customers.",
    },
    "default_ai_max_reply_chars": {
        "value": {"max_chars": 1200},
        "description": "Default safety ceiling for generated assistant replies.",
    },
}


def _mask(value: str | None, show_end: int = 4) -> str:
    v = (value or "").strip()
    if not v:
        return "Not configured"
    if len(v) <= show_end:
        return "*" * len(v)
    return f"{'*' * min(8, len(v) - show_end)}{v[-show_end:]}"


def _mask_email(email: str | None) -> str:
    v = (email or "").strip()
    if not v or "@" not in v:
        return "Not configured"
    local, domain = v.split("@", 1)
    head = local[:2] if len(local) > 2 else local[:1]
    return f"{head}***@{domain}"


def _ticket_row(
    t: SupportTicket,
    biz_name: str,
    user_email: str,
    admin_name: str | None,
    messages: list[SupportTicketMessage],
    *,
    include_internal: bool,
) -> dict:
    visible = [m for m in messages if include_internal or not m.is_internal]
    return {
        "id": t.id,
        "business_id": t.business_id,
        "business_name": biz_name,
        "user_id": t.user_id,
        "user_email": user_email,
        "assigned_admin_id": t.assigned_admin_id,
        "assigned_admin_name": admin_name,
        "subject": t.subject,
        "message": t.message,
        "status": t.status,
        "priority": t.priority,
        "admin_reply": t.admin_reply,
        "first_response_at": t.first_response_at.isoformat() if t.first_response_at else None,
        "resolved_at": t.resolved_at.isoformat() if t.resolved_at else None,
        "created_at": t.created_at.isoformat(),
        "updated_at": t.updated_at.isoformat(),
        "messages": [
            {
                "id": m.id,
                "sender_type": m.sender_type,
                "sender_id": m.sender_id,
                "sender_name": m.sender_name,
                "is_internal": bool(m.is_internal),
                "body": m.body,
                "created_at": m.created_at.isoformat(),
            }
            for m in visible
        ],
    }


def _db_latency_ms(db) -> tuple[bool, float]:
    start = time.perf_counter()
    try:
        db.execute(text("SELECT 1"))
        return True, round((time.perf_counter() - start) * 1000, 2)
    except Exception:
        return False, 0.0


def _worker_summary(db) -> list[dict]:
    rows = db.scalars(select(WorkerHeartbeat).order_by(WorkerHeartbeat.worker_name)).all()
    cutoff = now()
    out = []
    for hb in rows:
        age_sec = int((cutoff - hb.last_seen_at).total_seconds())
        out.append(
            {
                "worker_name": hb.worker_name,
                "status": "healthy" if age_sec <= 60 else "stale",
                "last_seen_at": hb.last_seen_at.isoformat(),
                "last_job_at": hb.last_job_at.isoformat() if hb.last_job_at else None,
                "age_seconds": max(0, age_sec),
                "details": hb.details or {},
            }
        )
    return out


# =========================================================================
# PLATFORM SUPER ADMIN ROUTES (requires independent PlatformAdmin session)
# =========================================================================


@router.get("/admin/overview")
def platform_overview(admin: PlatformAdmin = require_admin, db=dbdep):
    ensure_default_plans(db)
    db.commit()
    total_users = db.scalar(select(func.count(User.id))) or 0
    active_users = db.scalar(select(func.count(User.id)).filter(User.active.is_(True))) or 0
    suspended_users = total_users - active_users
    total_businesses = (
        db.scalar(select(func.count(Business.id)).filter(Business.deleted_at.is_(None))) or 0
    )
    suspended_businesses = (
        db.scalar(
            select(func.count(Business.id)).filter(
                Business.deleted_at.is_(None), Business.suspended_at.is_not(None)
            )
        )
        or 0
    )
    active_subscriptions = (
        db.scalar(select(func.count(Subscription.id)).filter(Subscription.status == "active"))
        or 0
    )
    paid_subscriptions = (
        db.scalar(
            select(func.count(Subscription.id))
            .join(Plan, Subscription.plan_id == Plan.id)
            .filter(Subscription.status == "active", Plan.price_inr_paise > 0)
        )
        or 0
    )

    plan_dist_rows = db.execute(
        select(Plan.code, func.count(Subscription.id))
        .outerjoin(
            Subscription,
            (Subscription.plan_id == Plan.id) & (Subscription.status == "active"),
        )
        .group_by(Plan.code)
        .order_by(Plan.sort_order)
    ).all()
    plan_distribution = {code: int(cnt or 0) for code, cnt in plan_dist_rows}

    total_revenue_paise = (
        db.scalar(
            select(func.coalesce(func.sum(PaymentTransaction.amount_paise), 0)).filter(
                PaymentTransaction.status.in_(["captured", "paid"])
            )
        )
        or 0
    )
    refunded_paise = (
        db.scalar(
            select(
                func.coalesce(
                    func.sum(
                        func.coalesce(
                            PaymentTransaction.refund_amount_paise,
                            PaymentTransaction.amount_paise,
                        )
                    ),
                    0,
                )
            ).filter(PaymentTransaction.status == "refunded")
        )
        or 0
    )
    month_start = now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    monthly_revenue_paise = (
        db.scalar(
            select(func.coalesce(func.sum(PaymentTransaction.amount_paise), 0)).filter(
                PaymentTransaction.status.in_(["captured", "paid"]),
                PaymentTransaction.created_at >= month_start,
            )
        )
        or 0
    )
    payment_counts = {
        "succeeded": int(
            db.scalar(
                select(func.count(PaymentTransaction.id)).filter(
                    PaymentTransaction.status.in_(["captured", "paid"])
                )
            )
            or 0
        ),
        "failed": int(
            db.scalar(
                select(func.count(PaymentTransaction.id)).filter(
                    PaymentTransaction.status == "failed"
                )
            )
            or 0
        ),
        "refunded": int(
            db.scalar(
                select(func.count(PaymentTransaction.id)).filter(
                    PaymentTransaction.status == "refunded"
                )
            )
            or 0
        ),
    }

    total_conversations = db.scalar(select(func.count(Thread.id))) or 0
    ai_logs = db.scalars(select(Usage).limit(2000)).all()
    ai_calls = len(ai_logs)
    ai_tokens = sum(
        int(c.get("total_tokens") or 0)
        for u in ai_logs
        for c in (u.calls or [])
    )
    ai_errors = (
        db.scalar(
            select(func.count(Usage.id)).filter(Usage.outcome.like("%error%"))
        )
        or 0
    )
    total_tickets = db.scalar(select(func.count(SupportTicket.id))) or 0
    open_tickets = (
        db.scalar(
            select(func.count(SupportTicket.id)).filter(
                SupportTicket.status.in_(["open", "in_progress"])
            )
        )
        or 0
    )
    wa_connected = (
        db.scalar(
            select(func.count(Channel.id)).filter(
                Channel.type == "whatsapp", Channel.status == "connected"
            )
        )
        or 0
    )
    ig_connected = (
        db.scalar(
            select(func.count(Channel.id)).filter(
                Channel.type == "instagram", Channel.status == "connected"
            )
        )
        or 0
    )
    db_ok, db_ms = _db_latency_ms(db)
    workers = _worker_summary(db)

    return {
        "total_users": int(total_users),
        "active_users": int(active_users),
        "suspended_users": int(suspended_users),
        "total_businesses": int(total_businesses),
        "suspended_businesses": int(suspended_businesses),
        "active_subscriptions": int(active_subscriptions),
        "paid_subscriptions": int(paid_subscriptions),
        "plan_distribution": plan_distribution,
        "total_revenue_inr": round(int(total_revenue_paise) / 100, 2),
        "refunded_inr": round(int(refunded_paise) / 100, 2),
        "monthly_revenue_inr": round(int(monthly_revenue_paise) / 100, 2),
        "payment_counts": payment_counts,
        "total_conversations": int(total_conversations),
        "ai_calls": int(ai_calls),
        "ai_tokens": int(ai_tokens),
        "ai_errors": int(ai_errors),
        "total_tickets": int(total_tickets),
        "open_tickets": int(open_tickets),
        "connected_whatsapp_channels": int(wa_connected),
        "connected_instagram_channels": int(ig_connected),
        "database": {"status": "healthy" if db_ok else "degraded", "latency_ms": db_ms},
        "workers": workers,
    }


@router.get("/admin/users")
def list_users(
    search: str = Query(default="", max_length=120),
    status: str = Query(default="all", pattern=r"^(all|active|suspended|unverified)$"),
    admin: PlatformAdmin = require_admin,
    db=dbdep,
):
    stmt = select(User)
    if search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.filter(or_(User.name.ilike(like), User.email.ilike(like)))
    if status == "active":
        stmt = stmt.filter(User.active.is_(True))
    elif status == "suspended":
        stmt = stmt.filter(User.active.is_(False))
    elif status == "unverified":
        stmt = stmt.filter(User.verified.is_(False))
    rows = db.scalars(stmt.order_by(desc(User.created_at)).limit(200)).all()
    if not rows:
        return []
    counts = dict(
        db.execute(
            select(Member.user_id, func.count(Member.id))
            .group_by(Member.user_id)
        ).all()
    )
    return [
        {
            "id": u.id,
            "name": u.name,
            "email": u.email,
            "verified": bool(u.verified),
            "active": bool(u.active),
            "businesses": int(counts.get(u.id, 0)),
            "created_at": u.created_at.isoformat(),
        }
        for u in rows
    ]


@router.get("/admin/users/{user_id}")
def get_user_detail(user_id: str, admin: PlatformAdmin = require_admin, db=dbdep):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    memberships = db.execute(
        select(Member, Business)
        .join(Business, Member.business_id == Business.id)
        .filter(Member.user_id == u.id)
    ).all()
    biz_items = []
    for m, b in memberships:
        sub_row = db.execute(
            select(Subscription, Plan)
            .join(Plan, Subscription.plan_id == Plan.id)
            .filter(Subscription.business_id == b.id)
        ).first()
        biz_items.append(
            {
                "id": b.id,
                "name": b.name,
                "role": m.role,
                "suspended_at": b.suspended_at.isoformat() if b.suspended_at else None,
                "deleted_at": b.deleted_at.isoformat() if b.deleted_at else None,
                "plan_code": sub_row[1].code if sub_row else "free",
                "subscription_status": sub_row[0].status if sub_row else "none",
            }
        )
    user_audits = db.scalars(
        select(Audit).filter_by(actor=u.id).order_by(desc(Audit.created_at)).limit(25)
    ).all()
    admin_actions = db.scalars(
        select(AdminAuditLog)
        .filter_by(target_type="user", target_id=u.id)
        .order_by(desc(AdminAuditLog.created_at))
        .limit(25)
    ).all()
    return {
        "id": u.id,
        "name": u.name,
        "email": u.email,
        "verified": bool(u.verified),
        "active": bool(u.active),
        "created_at": u.created_at.isoformat(),
        "updated_at": u.updated_at.isoformat(),
        "businesses": biz_items,
        "activity": [
            {
                "action": a.action,
                "business_id": a.business_id,
                "created_at": a.created_at.isoformat(),
            }
            for a in user_audits
        ],
        "admin_history": [
            {
                "action": a.action,
                "actor_email": a.actor_email,
                "details": a.details,
                "created_at": a.created_at.isoformat(),
            }
            for a in admin_actions
        ],
    }


@router.post("/admin/users/{user_id}/suspend")
def suspend_user(user_id: str, request: Request, admin: PlatformAdmin = require_admin, db=dbdep):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    u.active = False
    for r in db.scalars(select(Refresh).filter_by(user_id=u.id)).all():
        db.delete(r)
    record_audit(
        db,
        "user.suspended",
        admin=admin,
        target_type="user",
        target_id=u.id,
        details={"email": u.email},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"id": u.id, "active": False}


@router.post("/admin/users/{user_id}/activate")
def activate_user(user_id: str, request: Request, admin: PlatformAdmin = require_admin, db=dbdep):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    u.active = True
    record_audit(
        db,
        "user.reactivated",
        admin=admin,
        target_type="user",
        target_id=u.id,
        details={"email": u.email},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"id": u.id, "active": True}


@router.delete("/admin/users/{user_id}")
def delete_user_account(
    user_id: str, request: Request, admin: PlatformAdmin = require_admin, db=dbdep
):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "User not found.")
    prev_email = u.email
    u.active = False
    u.verified = False
    u.name = "Deleted User"
    u.email = f"deleted-{u.id}@deleted.replypilot.local"
    u.password_hash = "deleted:" + uuid.uuid4().hex
    for r in db.scalars(select(Refresh).filter_by(user_id=u.id)).all():
        db.delete(r)
    record_audit(
        db,
        "user.deleted",
        admin=admin,
        target_type="user",
        target_id=u.id,
        details={"previous_email": prev_email},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"id": u.id, "deleted": True}


@router.get("/admin/businesses")
def list_businesses(
    search: str = Query(default="", max_length=120),
    status: str = Query(default="all", pattern=r"^(all|active|suspended)$"),
    admin: PlatformAdmin = require_admin,
    db=dbdep,
):
    ensure_default_plans(db)
    db.commit()
    stmt = select(Business).filter(Business.deleted_at.is_(None))
    if search.strip():
        stmt = stmt.filter(Business.name.ilike(f"%{search.strip()}%"))
    if status == "active":
        stmt = stmt.filter(Business.suspended_at.is_(None))
    elif status == "suspended":
        stmt = stmt.filter(Business.suspended_at.is_not(None))
    businesses_list = db.scalars(stmt.order_by(desc(Business.created_at)).limit(200)).all()
    if not businesses_list:
        return []
    month = now().strftime("%Y-%m")
    items = []
    for b in businesses_list:
        sub_row = db.execute(
            select(Subscription, Plan)
            .join(Plan, Subscription.plan_id == Plan.id)
            .filter(Subscription.business_id == b.id)
        ).first()
        usage = db.scalar(select(UsageRecord).filter_by(business_id=b.id, period_month=month))
        convs = db.scalar(select(func.count(Thread.id)).filter_by(business_id=b.id)) or 0
        members = db.scalar(select(func.count(Member.id)).filter_by(business_id=b.id)) or 0
        owner_row = db.execute(
            select(User.email)
            .join(Member, Member.user_id == User.id)
            .filter(Member.business_id == b.id, Member.role == "owner")
            .limit(1)
        ).scalar()
        items.append(
            {
                "id": b.id,
                "name": b.name,
                "owner_email": owner_row or "",
                "suspended_at": b.suspended_at.isoformat() if b.suspended_at else None,
                "plan_code": sub_row[1].code if sub_row else "free",
                "plan_name": sub_row[1].name if sub_row else "Free",
                "subscription_status": sub_row[0].status if sub_row else "none",
                "ai_replies_used": usage.ai_replies if usage else 0,
                "ai_replies_limit": sub_row[1].monthly_ai_replies if sub_row else 50,
                "conversations": int(convs),
                "members": int(members),
                "created_at": b.created_at.isoformat(),
            }
        )
    return items


@router.get("/admin/businesses/{business_id}")
def get_business_detail(business_id: str, admin: PlatformAdmin = require_admin, db=dbdep):
    b = db.get(Business, business_id)
    if not b:
        raise HTTPException(404, "Business not found.")
    members = db.execute(
        select(Member, User)
        .join(User, Member.user_id == User.id)
        .filter(Member.business_id == b.id)
    ).all()
    sub_row = db.execute(
        select(Subscription, Plan)
        .join(Plan, Subscription.plan_id == Plan.id)
        .filter(Subscription.business_id == b.id)
    ).first()
    month = now().strftime("%Y-%m")
    usage = db.scalar(select(UsageRecord).filter_by(business_id=b.id, period_month=month))
    channels_rows = db.scalars(select(Channel).filter_by(business_id=b.id)).all()
    convs = db.scalar(select(func.count(Thread.id)).filter_by(business_id=b.id)) or 0
    contacts = db.scalar(select(func.count(Contact.id)).filter_by(business_id=b.id)) or 0
    leads = db.scalar(select(func.count(Lead.id)).filter_by(business_id=b.id)) or 0
    sources = db.scalar(select(func.count(Source.id)).filter_by(business_id=b.id)) or 0
    audits = db.scalars(
        select(Audit).filter_by(business_id=b.id).order_by(desc(Audit.created_at)).limit(25)
    ).all()
    return {
        "id": b.id,
        "name": b.name,
        "profile": b.profile or {},
        "suspended_at": b.suspended_at.isoformat() if b.suspended_at else None,
        "deleted_at": b.deleted_at.isoformat() if b.deleted_at else None,
        "created_at": b.created_at.isoformat(),
        "members": [
            {
                "user_id": u.id,
                "name": u.name,
                "email": u.email,
                "role": m.role,
                "active": bool(u.active),
            }
            for m, u in members
        ],
        "subscription": (
            {
                "id": sub_row[0].id,
                "plan_code": sub_row[1].code,
                "plan_name": sub_row[1].name,
                "status": sub_row[0].status,
                "provider": sub_row[0].provider,
                "period_end": sub_row[0].current_period_end.isoformat(),
                "ai_replies_used": usage.ai_replies if usage else 0,
                "ai_replies_limit": sub_row[1].monthly_ai_replies,
            }
            if sub_row
            else None
        ),
        "channels": [
            {
                "id": c.id,
                "channel_type": c.type,
                "status": c.status,
                "display_name": c.name or c.display_identifier,
                "phone_number_id": c.external_phone_id,
            }
            for c in channels_rows
        ],
        "counts": {
            "conversations": int(convs),
            "contacts": int(contacts),
            "leads": int(leads),
            "knowledge_sources": int(sources),
        },
        "activity": [
            {"action": a.action, "actor": a.actor, "created_at": a.created_at.isoformat()}
            for a in audits
        ],
    }


@router.post("/admin/businesses/{business_id}/suspend")
def suspend_business(
    business_id: str, request: Request, admin: PlatformAdmin = require_admin, db=dbdep
):
    b = db.get(Business, business_id)
    if not b or b.deleted_at is not None:
        raise HTTPException(404, "Business not found.")
    b.suspended_at = now()
    record_audit(
        db,
        "business.suspended",
        admin=admin,
        target_type="business",
        target_id=b.id,
        details={"name": b.name},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"id": b.id, "suspended": True}


@router.post("/admin/businesses/{business_id}/reactivate")
def reactivate_business(
    business_id: str, request: Request, admin: PlatformAdmin = require_admin, db=dbdep
):
    b = db.get(Business, business_id)
    if not b or b.deleted_at is not None:
        raise HTTPException(404, "Business not found.")
    b.suspended_at = None
    record_audit(
        db,
        "business.reactivated",
        admin=admin,
        target_type="business",
        target_id=b.id,
        details={"name": b.name},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"id": b.id, "suspended": False}


class PlanPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=300)
    price_inr_paise: int | None = Field(default=None, ge=0, le=100_000_000)
    max_businesses: int | None = Field(default=None, ge=1, le=1000)
    max_chatbots: int | None = Field(default=None, ge=1, le=1000)
    monthly_ai_replies: int | None = Field(default=None, ge=1, le=10_000_000)
    active: bool | None = None


@router.get("/admin/plans")
def admin_plans(admin: PlatformAdmin = require_admin, db=dbdep):
    ensure_default_plans(db)
    db.commit()
    plans = db.scalars(select(Plan).order_by(Plan.sort_order)).all()
    return [
        {
            "id": p.id,
            "code": p.code,
            "name": p.name,
            "description": p.description,
            "price_inr_paise": p.price_inr_paise,
            "price_inr": round(p.price_inr_paise / 100, 2),
            "max_businesses": p.max_businesses,
            "max_chatbots": p.max_chatbots,
            "monthly_ai_replies": p.monthly_ai_replies,
            "features": p.features,
            "active": bool(p.active),
        }
        for p in plans
    ]


@router.put("/admin/plans/{plan_id}")
def update_plan(
    plan_id: str,
    data: PlanPatch,
    request: Request,
    admin: PlatformAdmin = require_admin,
    db=dbdep,
):
    p = db.get(Plan, plan_id)
    if not p:
        raise HTTPException(404, "Plan not found.")
    changed = {}
    for field in (
        "name",
        "description",
        "price_inr_paise",
        "max_businesses",
        "max_chatbots",
        "monthly_ai_replies",
        "active",
    ):
        val = getattr(data, field)
        if val is not None:
            setattr(p, field, val)
            changed[field] = val
    record_audit(
        db,
        "plan.updated",
        admin=admin,
        target_type="plan",
        target_id=p.id,
        details={"code": p.code, "changes": changed},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"id": p.id, "code": p.code, "price_inr": round(p.price_inr_paise / 100, 2)}


@router.get("/admin/subscriptions")
def admin_subscriptions(
    status: str = Query(default="all", pattern=r"^(all|active|past_due|cancelled|expired)$"),
    plan_code: str = Query(default="", max_length=32),
    search: str = Query(default="", max_length=120),
    admin: PlatformAdmin = require_admin,
    db=dbdep,
):
    ensure_default_plans(db)
    db.commit()
    stmt = (
        select(Subscription, Business, Plan)
        .join(Business, Subscription.business_id == Business.id)
        .join(Plan, Subscription.plan_id == Plan.id)
    )
    if status != "all":
        stmt = stmt.filter(Subscription.status == status)
    if plan_code.strip():
        stmt = stmt.filter(Plan.code == plan_code.strip().lower())
    if search.strip():
        stmt = stmt.filter(Business.name.ilike(f"%{search.strip()}%"))
    rows = db.execute(stmt.order_by(desc(Subscription.updated_at)).limit(200)).all()
    month = now().strftime("%Y-%m")
    usages = {
        u.business_id: u.ai_replies
        for u in db.scalars(select(UsageRecord).filter_by(period_month=month)).all()
    }
    return [
        {
            "id": s.id,
            "business_id": b.id,
            "business_name": b.name,
            "plan_code": p.code,
            "plan_name": p.name,
            "price_inr": round(p.price_inr_paise / 100, 2),
            "status": s.status,
            "provider": s.provider,
            "cancel_at_period_end": bool(s.cancel_at_period_end),
            "current_period_start": s.current_period_start.isoformat(),
            "current_period_end": s.current_period_end.isoformat(),
            "ai_replies_used": int(usages.get(b.id, 0)),
            "ai_replies_limit": p.monthly_ai_replies,
        }
        for s, b, p in rows
    ]


@router.get("/admin/payments")
def admin_payments(
    status: str = Query(default="all", pattern=r"^(all|created|captured|paid|failed|refunded)$"),
    provider: str = Query(default="all", pattern=r"^(all|razorpay|cashfree)$"),
    search: str = Query(default="", max_length=120),
    admin: PlatformAdmin = require_admin,
    db=dbdep,
):
    stmt = (
        select(PaymentTransaction, Business.name, Plan.name)
        .join(Business, PaymentTransaction.business_id == Business.id)
        .join(Plan, PaymentTransaction.plan_id == Plan.id)
    )
    if status != "all":
        if status == "captured":
            stmt = stmt.filter(PaymentTransaction.status.in_(["captured", "paid"]))
        else:
            stmt = stmt.filter(PaymentTransaction.status == status)
    if provider != "all":
        stmt = stmt.filter(PaymentTransaction.provider == provider)
    if search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.filter(
            or_(
                Business.name.ilike(like),
                PaymentTransaction.order_id.ilike(like),
                PaymentTransaction.payment_id.ilike(like),
            )
        )
    rows = db.execute(stmt.order_by(desc(PaymentTransaction.created_at)).limit(200)).all()
    billing_webhooks = db.scalars(
        select(WebhookEvent)
        .filter(WebhookEvent.provider.in_(["billing", "razorpay", "cashfree"]))
        .order_by(desc(WebhookEvent.created_at))
        .limit(40)
    ).all()
    return {
        "transactions": [
            {
                "id": t.id,
                "business_id": t.business_id,
                "business_name": bname,
                "plan_name": pname,
                "provider": t.provider,
                "order_id": t.order_id,
                "payment_id": t.payment_id,
                "amount_paise": t.amount_paise,
                "amount_inr": round(t.amount_paise / 100, 2),
                "currency": t.currency,
                "status": t.status,
                "refund_id": t.refund_id,
                "refund_amount_inr": (
                    round(t.refund_amount_paise / 100, 2) if t.refund_amount_paise else None
                ),
                "refunded_at": t.refunded_at.isoformat() if t.refunded_at else None,
                "created_at": t.created_at.isoformat(),
            }
            for t, bname, pname in rows
        ],
        "webhooks": [
            {
                "id": w.id,
                "provider": w.provider,
                "event_id": w.event_key,
                "status": w.status,
                "error_message": w.error,
                "created_at": w.created_at.isoformat(),
            }
            for w in billing_webhooks
        ],
        "gateway_configured": payment_gateway.configured_provider() is not None,
        "provider": payment_gateway.configured_provider(),
    }


@router.get("/admin/payments/{transaction_id}/invoice")
def admin_payment_invoice(
    transaction_id: str, admin: PlatformAdmin = require_admin, db=dbdep
):
    row = db.execute(
        select(PaymentTransaction, Business, Plan)
        .join(Business, PaymentTransaction.business_id == Business.id)
        .join(Plan, PaymentTransaction.plan_id == Plan.id)
        .filter(PaymentTransaction.id == transaction_id)
    ).first()
    if not row:
        raise HTTPException(404, "Payment transaction not found.")
    t, b, p = row
    return {
        "invoice_number": f"RP-{t.created_at.strftime('%Y%m')}-{t.id[:8].upper()}",
        "issued_at": t.created_at.isoformat(),
        "status": t.status,
        "business_name": b.name,
        "business_id": b.id,
        "plan_name": p.name,
        "plan_code": p.code,
        "provider": t.provider,
        "order_id": t.order_id,
        "payment_id": t.payment_id,
        "amount_inr": round(t.amount_paise / 100, 2),
        "currency": t.currency,
        "refund_id": t.refund_id,
        "refund_amount_inr": (
            round(t.refund_amount_paise / 100, 2) if t.refund_amount_paise else None
        ),
        "refunded_at": t.refunded_at.isoformat() if t.refunded_at else None,
    }


class RefundBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    amount_paise: int | None = Field(default=None, ge=100)
    reason: str = Field(default="Requested via Platform Admin", max_length=240)


@router.post("/admin/payments/{transaction_id}/refund")
def refund_payment(
    transaction_id: str,
    data: RefundBody,
    request: Request,
    admin: PlatformAdmin = require_admin,
    db=dbdep,
):
    tx = db.get(PaymentTransaction, transaction_id)
    if not tx:
        raise HTTPException(404, "Payment transaction not found.")
    if tx.status == "refunded":
        raise HTTPException(409, "Payment has already been refunded.")
    if tx.status not in ("captured", "paid"):
        raise HTTPException(409, "Only confirmed captured payments can be refunded.")
    refund_amt = data.amount_paise if data.amount_paise is not None else tx.amount_paise
    if refund_amt > tx.amount_paise:
        raise HTTPException(422, "Refund amount exceeds captured payment amount.")
    refund_ref = f"rf_{tx.id[:12]}_{uuid.uuid4().hex[:6]}"
    try:
        result = payment_gateway.issue_provider_refund(
            tx.provider,
            tx.order_id,
            tx.payment_id,
            refund_amt,
            refund_ref,
            data.reason,
        )
    except payment_gateway.PaymentError as exc:
        record_audit(
            db,
            "payment.refund_failed",
            admin=admin,
            target_type="payment_transaction",
            target_id=tx.id,
            details={"provider": tx.provider, "error": exc.detail},
            ip_address=client_ip(request),
        )
        db.commit()
        raise HTTPException(exc.status, exc.detail)

    tx.status = "refunded"
    tx.refund_id = result["refund_id"]
    tx.refund_amount_paise = result.get("amount_paise") or refund_amt
    tx.refunded_at = now()
    record_audit(
        db,
        "payment.refund_issued",
        admin=admin,
        target_type="payment_transaction",
        target_id=tx.id,
        details={
            "provider": tx.provider,
            "refund_id": tx.refund_id,
            "amount_paise": tx.refund_amount_paise,
            "reason": data.reason,
        },
        ip_address=client_ip(request),
    )
    db.commit()
    return {
        "id": tx.id,
        "status": tx.status,
        "refund_id": tx.refund_id,
        "refund_amount_inr": round(tx.refund_amount_paise / 100, 2),
        "refunded_at": tx.refunded_at.isoformat(),
    }


@router.get("/admin/ai")
def admin_ai_monitoring(admin: PlatformAdmin = require_admin, db=dbdep):
    rows = db.execute(
        select(Usage, Business.name)
        .join(Business, Usage.business_id == Business.id)
        .order_by(desc(Usage.created_at))
        .limit(2000)
    ).all()
    total_calls = len(rows)
    total_tokens = 0
    errors = 0
    biz_map: dict[str, dict] = {}
    model_map: dict[str, dict] = {}
    recent_errors = []

    for u, bname in rows:
        is_err = "error" in (u.outcome or "").lower()
        if is_err:
            errors += 1
            if len(recent_errors) < 20:
                recent_errors.append(
                    {
                        "business_name": bname,
                        "outcome": u.outcome,
                        "model": (u.calls[0].get("model") if u.calls else None) or settings.gemini_chat_model,
                        "created_at": u.created_at.isoformat(),
                    }
                )
        row_tokens = 0
        for c in u.calls or []:
            tok = int(c.get("total_tokens") or 0)
            row_tokens += tok
            m = c.get("model") or settings.gemini_chat_model or "default"
            mm = model_map.setdefault(m, {"model": m, "calls": 0, "tokens": 0})
            mm["calls"] += 1
            mm["tokens"] += tok
        total_tokens += row_tokens
        bm = biz_map.setdefault(
            u.business_id,
            {
                "business_name": bname,
                "business_id": u.business_id,
                "calls": 0,
                "tokens": 0,
                "last_used": u.created_at.isoformat(),
            },
        )
        bm["calls"] += 1
        bm["tokens"] += row_tokens

    top_businesses = sorted(biz_map.values(), key=lambda x: x["calls"], reverse=True)[:30]
    by_model = sorted(model_map.values(), key=lambda x: x["calls"], reverse=True)
    return {
        "total_calls": int(total_calls),
        "total_tokens": int(total_tokens),
        "failed_calls": int(errors),
        "models_configured": {
            "gemini_configured": bool(settings.gemini_api_key),
            "chat_model": settings.gemini_chat_model,
            "embed_model": settings.gemini_embed_model,
        },
        "by_model": by_model,
        "top_businesses": top_businesses,
        "recent_errors": recent_errors,
    }


@router.get("/admin/integrations")
def admin_integrations(admin: PlatformAdmin = require_admin, db=dbdep):
    wa_channels = db.execute(
        select(Channel, Business.name)
        .join(Business, Channel.business_id == Business.id)
        .filter(Channel.type == "whatsapp")
        .order_by(desc(Channel.updated_at))
        .limit(100)
    ).all()
    ig_channels = db.execute(
        select(Channel, Business.name)
        .join(Business, Channel.business_id == Business.id)
        .filter(Channel.type == "instagram")
        .order_by(desc(Channel.updated_at))
        .limit(100)
    ).all()
    webhooks = db.scalars(
        select(WebhookEvent).order_by(desc(WebhookEvent.created_at)).limit(50)
    ).all()
    return {
        "platform_config": {
            "gemini_configured": bool(settings.gemini_api_key),
            "qdrant_configured": bool(settings.qdrant_url),
            "redis_configured": bool(settings.redis_url),
            "smtp_configured": bool(
                (settings.brevo_api_key and settings.smtp_from)
                or (settings.smtp_host and settings.smtp_from)
            ),
            "smtp_host": "api.brevo.com (HTTPS)" if settings.brevo_api_key else (settings.smtp_host or "Not configured"),
            "smtp_from_masked": _mask_email(settings.smtp_from),
            "whatsapp_meta_configured": bool(settings.meta_app_id and settings.meta_app_secret),
            "whatsapp_app_id_masked": _mask(settings.meta_app_id),
            "instagram_meta_configured": bool(settings.meta_app_id and settings.meta_app_secret),
            "razorpay_configured": bool(settings.razorpay_key_id and settings.razorpay_key_secret),
            "razorpay_key_masked": _mask(settings.razorpay_key_id),
            "cashfree_configured": bool(settings.cashfree_app_id and settings.cashfree_secret_key),
            "cashfree_env": settings.cashfree_env,
        },
        "whatsapp": [
            {
                "id": c.id,
                "business_name": bname,
                "status": c.status,
                "display_name": c.name or c.display_identifier or c.external_phone_id,
                "updated_at": c.updated_at.isoformat(),
            }
            for c, bname in wa_channels
        ],
        "instagram": [
            {
                "id": c.id,
                "business_name": bname,
                "status": c.status,
                "display_name": c.name or c.display_identifier or c.external_account_id,
                "updated_at": c.updated_at.isoformat(),
            }
            for c, bname in ig_channels
        ],
        "recent_webhooks": [
            {
                "id": w.id,
                "provider": w.provider,
                "event_id": w.event_key,
                "status": w.status,
                "error_message": w.error,
                "created_at": w.created_at.isoformat(),
            }
            for w in webhooks
        ],
    }


@router.get("/admin/health")
def admin_system_health(admin: PlatformAdmin = require_admin, db=dbdep):
    db_ok, db_ms = _db_latency_ms(db)
    workers = _worker_summary(db)
    queued_sources = (
        db.scalar(
            select(func.count(Source.id)).filter(
                Source.status.in_(["queued", "processing", "pending"])
            )
        )
        or 0
    )
    failed_sources = (
        db.scalar(select(func.count(Source.id)).filter(Source.status == "failed")) or 0
    )
    failed_webhooks = (
        db.scalar(select(func.count(WebhookEvent.id)).filter(WebhookEvent.status == "failed"))
        or 0
    )
    channel_errors = db.scalars(
        select(ChannelEvent)
        .filter(ChannelEvent.status != "ok")
        .order_by(desc(ChannelEvent.created_at))
        .limit(20)
    ).all()
    webhook_errors = db.scalars(
        select(WebhookEvent)
        .filter(WebhookEvent.status == "failed")
        .order_by(desc(WebhookEvent.created_at))
        .limit(20)
    ).all()
    failed_billing_webhooks = (
        db.scalar(
            select(func.count(WebhookEvent.id)).filter(
                WebhookEvent.provider.in_(["billing", "razorpay", "cashfree"]),
                WebhookEvent.status == "failed",
            )
        )
        or 0
    )
    past_due_subs = (
        db.scalar(
            select(func.count(Subscription.id)).filter(
                Subscription.status.in_(["past_due", "grace"])
            )
        )
        or 0
    )
    scheduled_downgrades = (
        db.scalar(
            select(func.count(Subscription.id)).filter(
                Subscription.cancel_at_period_end.is_(True)
            )
        )
        or 0
    )
    alerts = []
    if not workers:
        alerts.append(
            {
                "code": "worker_missing",
                "severity": "warning",
                "message": "No active background worker heartbeat recorded. Scheduled downgrades and background jobs require worker.py running.",
            }
        )
    for w in workers:
        if w["status"] == "stale":
            alerts.append(
                {
                    "code": "worker_stale",
                    "severity": "error",
                    "message": f"Background worker '{w['worker_name']}' heartbeat is stale ({w['age_seconds']}s ago).",
                }
            )
    if failed_billing_webhooks:
        alerts.append(
            {
                "code": "payment_webhook_failed",
                "severity": "error",
                "message": f"{int(failed_billing_webhooks)} failed payment webhook event(s) require review.",
            }
        )
    return {
        "database": {"status": "healthy" if db_ok else "degraded", "latency_ms": db_ms},
        "workers": workers,
        "alerts": alerts,
        "billing_monitoring": {
            "failed_payment_webhooks": int(failed_billing_webhooks),
            "past_due_subscriptions": int(past_due_subs),
            "scheduled_downgrades": int(scheduled_downgrades),
        },
        "queues": {
            "knowledge_pending": int(queued_sources),
            "knowledge_failed": int(failed_sources),
            "webhook_failed": int(failed_webhooks),
        },
        "services": {
            "gemini": "configured" if settings.gemini_api_key else "unconfigured",
            "qdrant": "configured" if settings.qdrant_url else "unconfigured",
            "redis": "configured" if settings.redis_url else "unconfigured",
            "smtp": "configured" if ((settings.brevo_api_key and settings.smtp_from) or (settings.smtp_host and settings.smtp_from)) else "unconfigured",
            "payments": payment_gateway.configured_provider() or "unconfigured",
        },
        "recent_errors": [
            {
                "source": "webhook:" + w.provider,
                "message": w.error or "Webhook error",
                "created_at": w.created_at.isoformat(),
            }
            for w in webhook_errors
        ]
        + [
            {
                "source": "channel:" + e.event_type,
                "message": e.detail or "Channel error",
                "created_at": e.created_at.isoformat(),
            }
            for e in channel_errors
        ],
    }


@router.post("/admin/billing/reconcile")
def admin_reconcile_billing(
    request: Request, admin: PlatformAdmin = require_admin, db=dbdep
):
    from . import billing as billing_mod

    res = billing_mod.reconcile_subscriptions(db)
    record_audit(
        db,
        "billing.reconcile",
        admin=admin,
        target_type="subscription",
        details=res,
        ip_address=client_ip(request),
    )
    db.commit()
    return {"ok": True, **res}


@router.get("/admin/settings")
def get_platform_settings(admin: PlatformAdmin = require_admin, db=dbdep):
    stored = {s.key: s for s in db.scalars(select(PlatformSetting)).all()}
    items = []
    for key, default_info in DEFAULT_PLATFORM_SETTINGS.items():
        row = stored.get(key)
        items.append(
            {
                "key": key,
                "value": row.value if row else default_info["value"],
                "description": row.description if row else default_info["description"],
                "updated_at": row.updated_at.isoformat() if row else None,
            }
        )
    return {"settings": items}


class PlatformSettingPut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=2, max_length=80)
    value: dict


@router.put("/admin/settings")
def update_platform_setting(
    data: PlatformSettingPut,
    request: Request,
    admin: PlatformAdmin = require_admin,
    db=dbdep,
):
    if data.key not in DEFAULT_PLATFORM_SETTINGS:
        raise HTTPException(400, "Unknown platform setting key.")
    row = db.scalar(select(PlatformSetting).filter_by(key=data.key))
    if not row:
        row = PlatformSetting(
            key=data.key,
            value=data.value,
            description=DEFAULT_PLATFORM_SETTINGS[data.key]["description"],
            updated_by_admin_id=admin.id,
        )
        db.add(row)
    else:
        row.value = data.value
        row.updated_by_admin_id = admin.id
    record_audit(
        db,
        "platform_setting.updated",
        admin=admin,
        target_type="platform_setting",
        target_id=data.key,
        details={"value": data.value},
        ip_address=client_ip(request),
    )
    db.commit()
    return {"key": row.key, "value": row.value, "updated_at": row.updated_at.isoformat()}


@router.get("/admin/audit-logs")
def admin_audit_logs(
    action: str = Query(default="", max_length=80),
    actor: str = Query(default="", max_length=120),
    target_type: str = Query(default="", max_length=40),
    scope: str = Query(default="admin", pattern=r"^(admin|tenant)$"),
    admin: PlatformAdmin = require_admin,
    db=dbdep,
):
    if scope == "tenant":
        stmt = (
            select(Audit, Business.name)
            .outerjoin(Business, Audit.business_id == Business.id)
            .order_by(desc(Audit.created_at))
            .limit(100)
        )
        if action.strip():
            stmt = stmt.filter(Audit.action.ilike(f"%{action.strip()}%"))
        rows = db.execute(stmt).all()
        return [
            {
                "id": a.id,
                "action": a.action,
                "actor": a.actor,
                "target_type": "business",
                "target_id": bname or a.business_id or "Platform",
                "details": {},
                "created_at": a.created_at.isoformat(),
            }
            for a, bname in rows
        ]

    stmt = select(AdminAuditLog)
    if action.strip():
        stmt = stmt.filter(AdminAuditLog.action.ilike(f"%{action.strip()}%"))
    if actor.strip():
        stmt = stmt.filter(AdminAuditLog.actor_email.ilike(f"%{actor.strip()}%"))
    if target_type.strip():
        stmt = stmt.filter(AdminAuditLog.target_type == target_type.strip())
    rows = db.scalars(stmt.order_by(desc(AdminAuditLog.created_at)).limit(150)).all()
    return [
        {
            "id": r.id,
            "action": r.action,
            "actor": r.actor_email,
            "target_type": r.target_type,
            "target_id": r.target_id,
            "details": r.details or {},
            "ip_address": r.ip_address,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


# =========================================================================
# GLOBAL SUPPORT TICKETS (Admin) & TENANT SUPPORT TICKETS (Customer)
# =========================================================================


class TicketIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    business_id: str = Field(min_length=1, max_length=36)
    subject: str = Field(min_length=3, max_length=160)
    message: str = Field(min_length=5, max_length=4000)
    priority: str = Field(default="normal", pattern=r"^(low|normal|high|urgent)$")


class CustomerTicketReply(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=4000)


@router.get("/support/tickets")
def list_my_tickets(
    business_id: str | None = None, user: User = auth, db=dbdep
):
    stmt = (
        select(SupportTicket, Business.name)
        .join(Business, SupportTicket.business_id == Business.id)
        .join(Member, Member.business_id == Business.id)
        .filter(Member.user_id == user.id)
    )
    if business_id:
        tenant(business_id, user, db)
        stmt = stmt.filter(SupportTicket.business_id == business_id)
    rows = db.execute(stmt.order_by(desc(SupportTicket.created_at)).limit(100)).all()
    ticket_ids = [t.id for t, _ in rows]
    msgs_by_ticket: dict[str, list[SupportTicketMessage]] = {tid: [] for tid in ticket_ids}
    if ticket_ids:
        for m in db.scalars(
            select(SupportTicketMessage)
            .filter(
                SupportTicketMessage.ticket_id.in_(ticket_ids),
                SupportTicketMessage.is_internal.is_(False),
            )
            .order_by(SupportTicketMessage.created_at)
        ).all():
            msgs_by_ticket.setdefault(m.ticket_id, []).append(m)
    return [
        _ticket_row(
            t,
            bname,
            user.email,
            None,
            msgs_by_ticket.get(t.id, []),
            include_internal=False,
        )
        for t, bname in rows
    ]


@router.post("/support/tickets", status_code=201)
def create_ticket(data: TicketIn, user: User = auth, db=dbdep):
    tenant(data.business_id, user, db)
    t = SupportTicket(
        business_id=data.business_id,
        user_id=user.id,
        subject=data.subject,
        message=data.message,
        priority=data.priority,
        status="open",
    )
    db.add(t)
    db.flush()
    db.add(
        SupportTicketMessage(
            ticket_id=t.id,
            business_id=data.business_id,
            sender_type="customer",
            sender_id=user.id,
            sender_name=user.name or user.email,
            is_internal=False,
            body=data.message,
        )
    )
    db.add(Audit(actor=user.id, business_id=data.business_id, action="ticket.created"))
    db.commit()
    return {"id": t.id, "status": t.status}


@router.post("/support/tickets/{ticket_id}/reply", status_code=201)
def customer_reply_ticket(
    ticket_id: str, data: CustomerTicketReply, user: User = auth, db=dbdep
):
    t = db.get(SupportTicket, ticket_id)
    if not t:
        raise HTTPException(404, "Ticket not found.")
    tenant(t.business_id, user, db)
    msg = SupportTicketMessage(
        ticket_id=t.id,
        business_id=t.business_id,
        sender_type="customer",
        sender_id=user.id,
        sender_name=user.name or user.email,
        is_internal=False,
        body=data.message,
    )
    db.add(msg)
    if t.status in ("resolved", "closed"):
        t.status = "open"
    t.updated_at = now()
    db.commit()
    return {"id": msg.id, "status": t.status}


@router.get("/admin/tickets")
def list_all_tickets(
    status: str = Query(default="all", pattern=r"^(all|open|in_progress|resolved|closed)$"),
    priority: str = Query(default="all", pattern=r"^(all|low|normal|high|urgent)$"),
    assigned_admin_id: str = Query(default="", max_length=36),
    search: str = Query(default="", max_length=120),
    admin: PlatformAdmin = require_admin,
    db=dbdep,
):
    stmt = (
        select(SupportTicket, Business.name, User.email, PlatformAdmin.name)
        .join(Business, SupportTicket.business_id == Business.id)
        .outerjoin(User, SupportTicket.user_id == User.id)
        .outerjoin(PlatformAdmin, SupportTicket.assigned_admin_id == PlatformAdmin.id)
    )
    if status != "all":
        stmt = stmt.filter(SupportTicket.status == status)
    if priority != "all":
        stmt = stmt.filter(SupportTicket.priority == priority)
    if assigned_admin_id == "unassigned":
        stmt = stmt.filter(SupportTicket.assigned_admin_id.is_(None))
    elif assigned_admin_id:
        stmt = stmt.filter(SupportTicket.assigned_admin_id == assigned_admin_id)
    if search.strip():
        like = f"%{search.strip()}%"
        stmt = stmt.filter(
            or_(
                SupportTicket.subject.ilike(like),
                SupportTicket.message.ilike(like),
                Business.name.ilike(like),
                User.email.ilike(like),
            )
        )
    rows = db.execute(stmt.order_by(desc(SupportTicket.created_at)).limit(200)).all()
    ticket_ids = [t.id for t, _, _, _ in rows]
    msgs_by_ticket: dict[str, list[SupportTicketMessage]] = {tid: [] for tid in ticket_ids}
    if ticket_ids:
        for m in db.scalars(
            select(SupportTicketMessage)
            .filter(SupportTicketMessage.ticket_id.in_(ticket_ids))
            .order_by(SupportTicketMessage.created_at)
        ).all():
            msgs_by_ticket.setdefault(m.ticket_id, []).append(m)
    return [
        _ticket_row(
            t,
            bname,
            email or "",
            aname,
            msgs_by_ticket.get(t.id, []),
            include_internal=True,
        )
        for t, bname, email, aname in rows
    ]


@router.get("/admin/tickets/{ticket_id}")
def get_admin_ticket(ticket_id: str, admin: PlatformAdmin = require_admin, db=dbdep):
    row = db.execute(
        select(SupportTicket, Business.name, User.email, PlatformAdmin.name)
        .join(Business, SupportTicket.business_id == Business.id)
        .outerjoin(User, SupportTicket.user_id == User.id)
        .outerjoin(PlatformAdmin, SupportTicket.assigned_admin_id == PlatformAdmin.id)
        .filter(SupportTicket.id == ticket_id)
    ).first()
    if not row:
        raise HTTPException(404, "Ticket not found.")
    t, bname, email, aname = row
    msgs = db.scalars(
        select(SupportTicketMessage)
        .filter_by(ticket_id=t.id)
        .order_by(SupportTicketMessage.created_at)
    ).all()
    return _ticket_row(t, bname, email or "", aname, msgs, include_internal=True)


class TicketPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    status: str | None = Field(default=None, pattern=r"^(open|in_progress|resolved|closed)$")
    priority: str | None = Field(default=None, pattern=r"^(low|normal|high|urgent)$")
    assigned_admin_id: str | None = Field(default=None, max_length=36)
    admin_reply: str | None = Field(default=None, max_length=4000)
    is_internal: bool = False


@router.patch("/admin/tickets/{ticket_id}")
def update_ticket(
    ticket_id: str,
    data: TicketPatch,
    request: Request,
    admin: PlatformAdmin = require_admin,
    db=dbdep,
):
    t = db.get(SupportTicket, ticket_id)
    if not t:
        raise HTTPException(404, "Ticket not found.")
    ts = now()
    if data.status is not None:
        t.status = data.status
        if data.status in ("resolved", "closed") and t.resolved_at is None:
            t.resolved_at = ts
        elif data.status in ("open", "in_progress"):
            t.resolved_at = None
    if data.priority is not None:
        t.priority = data.priority
    if data.assigned_admin_id is not None:
        if data.assigned_admin_id == "":
            t.assigned_admin_id = None
        else:
            assignee = db.get(PlatformAdmin, data.assigned_admin_id)
            if not assignee or not assignee.active:
                raise HTTPException(404, "Assigned platform admin not found.")
            t.assigned_admin_id = assignee.id
        record_audit(
            db,
            "ticket.assigned",
            admin=admin,
            target_type="support_ticket",
            target_id=t.id,
            details={"assigned_admin_id": t.assigned_admin_id},
            ip_address=client_ip(request),
        )
    if data.admin_reply is not None and data.admin_reply.strip():
        body = data.admin_reply.strip()
        msg = SupportTicketMessage(
            ticket_id=t.id,
            business_id=t.business_id,
            sender_type="admin",
            sender_id=admin.id,
            sender_name=admin.name or admin.email,
            is_internal=bool(data.is_internal),
            body=body,
        )
        db.add(msg)
        if not data.is_internal:
            t.admin_reply = body
            if t.first_response_at is None:
                t.first_response_at = ts
            if t.status == "open" and data.status is None:
                t.status = "in_progress"
        record_audit(
            db,
            "ticket.internal_note" if data.is_internal else "ticket.replied",
            admin=admin,
            target_type="support_ticket",
            target_id=t.id,
            details={"status": t.status, "internal": bool(data.is_internal)},
            ip_address=client_ip(request),
        )
    else:
        record_audit(
            db,
            "ticket.updated",
            admin=admin,
            target_type="support_ticket",
            target_id=t.id,
            details={"status": t.status, "priority": t.priority},
            ip_address=client_ip(request),
        )
    t.updated_at = ts
    db.commit()
    return {
        "id": t.id,
        "status": t.status,
        "priority": t.priority,
        "assigned_admin_id": t.assigned_admin_id,
        "first_response_at": t.first_response_at.isoformat() if t.first_response_at else None,
        "resolved_at": t.resolved_at.isoformat() if t.resolved_at else None,
    }


class EnquiryIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    company: str = Field(default="", max_length=120)
    message: str = Field(min_length=5, max_length=4000)


@router.post("/public/contact", status_code=201)
def submit_enquiry(data: EnquiryIn, db=dbdep):
    row = Enquiry(
        name=data.name,
        email=data.email.lower(),
        company=data.company,
        message=data.message,
    )
    db.add(row)
    db.commit()
    return {"id": row.id, "ok": True, "received": True}


@router.get("/admin/enquiries")
def list_enquiries(admin: PlatformAdmin = require_admin, db=dbdep):
    rows = db.scalars(select(Enquiry).order_by(desc(Enquiry.created_at)).limit(100)).all()
    return [
        {
            "id": e.id,
            "name": e.name,
            "email": e.email,
            "company": e.company,
            "message": e.message,
            "created_at": e.created_at.isoformat(),
        }
        for e in rows
    ]
