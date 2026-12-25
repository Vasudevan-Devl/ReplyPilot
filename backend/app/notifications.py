"""In-app notifications and per-user notification preference management."""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, update
from .auth import auth, dbdep
from .businesses import tenant
from .crm_models import Notification, NotificationPreference
from .models import User, now
from .realtime import notify

router = APIRouter(prefix="/notifications")

DEFAULT_PREFS = {
    "new_conversation": True,
    "new_lead": True,
    "unanswered_question": True,
    "handoff_requested": True,
    "agent_reply": True,
    "system_alerts": True,
    "failed_message": True,
    "channel_disconnected": True,
    "knowledge_completed": True,
    "subscription_expiry": True,
    "usage_limit": True,
    "email_alerts": False,
}

CHANNEL_CATEGORIES = (
    "new_conversation",
    "unanswered_question",
    "handoff_requested",
    "new_lead",
    "agent_reply",
    "system_alerts",
)


def _default_channels(flat: dict) -> dict:
    email_on = bool(flat.get("email_alerts", False))
    return {
        k: {
            "in_app": bool(flat.get(k, True)),
            "email": email_on and bool(flat.get(k, True)),
        }
        for k in CHANNEL_CATEGORIES
    }


def user_prefs(db, user_id: str) -> dict:
    row = db.scalar(select(NotificationPreference).filter_by(user_id=user_id))
    merged = dict(DEFAULT_PREFS)
    raw_channels = {}
    if row and isinstance(row.settings, dict):
        for k in DEFAULT_PREFS:
            if k in row.settings:
                merged[k] = bool(row.settings[k])
        if isinstance(row.settings.get("channels"), dict):
            raw_channels = row.settings["channels"]
    channels = _default_channels(merged)
    for k in CHANNEL_CATEGORIES:
        if isinstance(raw_channels.get(k), dict):
            channels[k] = {
                "in_app": bool(raw_channels[k].get("in_app", channels[k]["in_app"])),
                "email": bool(raw_channels[k].get("email", channels[k]["email"])),
            }
            merged[k] = channels[k]["in_app"]
    merged["channels"] = channels
    return merged


def push(
    db,
    business_id: str,
    kind: str,
    title: str,
    body: str = "",
    link: str = "",
    user_id: str | None = None,
) -> Notification:
    item = Notification(
        business_id=business_id,
        user_id=user_id,
        kind=kind[:40],
        title=title[:160],
        body=body[:500],
        link=link[:160],
    )
    db.add(item)
    return item


def emit_realtime(business_id: str):
    notify(business_id, None, event="notification", audience="team")


@router.get("")
def list_notifications(
    ctx=Depends(tenant),
    user: User = auth,
    db=dbdep,
    limit: int = Query(40, ge=1, le=100),
):
    b, _ = ctx
    prefs = user_prefs(db, user.id)
    enabled_kinds = {k for k, v in prefs.items() if k != "email_alerts" and v}
    rows = db.scalars(
        select(Notification)
        .where(
            Notification.business_id == b.id,
            (Notification.user_id.is_(None)) | (Notification.user_id == user.id),
        )
        .order_by(Notification.created_at.desc())
        .limit(limit * 2)
    ).all()
    filtered = [n for n in rows if n.kind in enabled_kinds or n.kind not in DEFAULT_PREFS][:limit]
    unread = sum(1 for n in filtered if n.read_at is None)
    return {
        "unread": unread,
        "items": [
            {
                "id": n.id,
                "kind": n.kind,
                "title": n.title,
                "body": n.body,
                "link": n.link,
                "read": n.read_at is not None,
                "at": n.created_at.isoformat() + "Z",
            }
            for n in filtered
        ],
    }


class MarkRead(BaseModel):
    notification_id: str | None = None


@router.post("/read")
def mark_read(data: MarkRead, ctx=Depends(tenant), user: User = auth, db=dbdep):
    b, _ = ctx
    q = update(Notification).where(
        Notification.business_id == b.id,
        Notification.read_at.is_(None),
        (Notification.user_id.is_(None)) | (Notification.user_id == user.id),
    )
    if data.notification_id:
        q = q.where(Notification.id == data.notification_id)
    db.execute(q.values(read_at=now()))
    db.commit()
    return {"ok": True}


@router.get("/preferences")
def get_preferences(user: User = auth, db=dbdep):
    return user_prefs(db, user.id)


class ChannelPrefs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    in_app: bool = True
    email: bool = False


class PrefsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_conversation: bool = True
    new_lead: bool = True
    unanswered_question: bool = True
    handoff_requested: bool = True
    agent_reply: bool = True
    system_alerts: bool = True
    failed_message: bool = True
    channel_disconnected: bool = True
    knowledge_completed: bool = True
    subscription_expiry: bool = True
    usage_limit: bool = True
    email_alerts: bool = False
    channels: dict[str, ChannelPrefs] | None = None


@router.put("/preferences")
def save_preferences(data: PrefsUpdate, user: User = auth, db=dbdep):
    row = db.scalar(
        select(NotificationPreference).filter_by(user_id=user.id).with_for_update()
    )
    if not row:
        row = NotificationPreference(user_id=user.id, settings={})
        db.add(row)
    payload = data.model_dump(exclude={"channels"})
    if data.channels is not None:
        channels = {}
        for k in CHANNEL_CATEGORIES:
            cp = data.channels.get(k)
            channels[k] = (
                cp.model_dump()
                if cp
                else {"in_app": bool(payload.get(k, True)), "email": bool(payload.get("email_alerts", False))}
            )
            payload[k] = channels[k]["in_app"]
        payload["email_alerts"] = any(v["email"] for v in channels.values())
        payload["channels"] = channels
    else:
        payload["channels"] = _default_channels(payload)
    row.settings = payload
    db.commit()
    return user_prefs(db, user.id)
