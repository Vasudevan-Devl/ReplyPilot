"""Multi-tenant messaging channels and official Meta WhatsApp Cloud API webhooks."""

import hmac
import jwt
import time
from datetime import timedelta
from urllib.parse import urlencode
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from . import ai, gemini, rag, crm, notifications, billing
from .ai_models import Usage
from .auth import auth, dbdep, digest
from .businesses import require, tenant
from .channel_models import Channel, ChannelCredential, ChannelEvent, WebhookEvent
from .config import settings
from .crypto import decrypt_secret, encrypt_secret, verify_meta_signature
from .inbox_models import Contact
from .integrations import whatsapp, instagram
from .models import Audit, Business, now, uid
from .realtime import notify
from .widget import append, commit_event, contact_for
from .widget_models import Message, Thread, Widget

router = APIRouter(prefix="/channels")
webhooks = APIRouter(prefix="/webhooks")


def _stamp(dt):
    return dt.isoformat() + "Z" if dt else None


def _channel_view(ch: Channel | None, kind: str, role: str, events=None) -> dict:
    server_ready = bool(settings.meta_app_id and settings.meta_app_secret)
    if kind == "whatsapp":
        webhook_url = settings.origin.rstrip("/") + "/webhooks/whatsapp"
        verify_ready = bool(
            settings.whatsapp_verify_token
            or (ch and (ch.config or {}).get("verify_token_digest"))
        )
        base = dict(
            type="whatsapp",
            status=ch.status if ch else "unconfigured",
            enabled=ch.enabled if ch else False,
            display_identifier=ch.display_identifier if ch else "",
            server_configured=server_ready,
            embedded_signup_configured=bool(server_ready and settings.whatsapp_config_id),
        )
        if role not in ("owner", "admin"):
            return base
        cfg = (ch.config or {}) if ch else {}
        return base | dict(
            waba_id=ch.external_account_id if ch else "",
            phone_number_id=ch.external_phone_id if ch else "",
            verified_name=cfg.get("verified_name", ""),
            quality_rating=cfg.get("quality_rating", ""),
            webhook_url=webhook_url,
            verify_token_configured=verify_ready,
            last_event_at=cfg.get("last_event_at"),
            last_error=cfg.get("last_error", ""),
            recent_events=events or [],
        )
    if kind == "instagram":
        webhook_url = settings.origin.rstrip("/") + "/webhooks/instagram"
        verify_ready = bool(
            settings.instagram_verify_token
            or (ch and (ch.config or {}).get("verify_token_digest"))
        )
        base = dict(
            type="instagram",
            status=ch.status if ch else "unconfigured",
            enabled=ch.enabled if ch else False,
            display_identifier=ch.display_identifier if ch else "",
            server_configured=server_ready,
        )
        if role not in ("owner", "admin"):
            return base
        cfg = (ch.config or {}) if ch else {}
        return base | dict(
            account_id=ch.external_account_id if ch else "",
            page_id=ch.external_phone_id if ch else "",
            webhook_url=webhook_url,
            verify_token_configured=verify_ready,
            last_event_at=cfg.get("last_event_at"),
            last_error=cfg.get("last_error", ""),
            recent_events=events or [],
        )
    return dict(type=kind, status="unconfigured", enabled=False)


@router.get("")
def list_channels(ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    widget = db.scalar(select(Widget).filter_by(business_id=b.id))
    widget_status = "unconfigured"
    if widget:
        widget_status = (
            "connected"
            if widget.config.get("enabled") and widget.verified
            else "configured"
        )
    channels = {
        c.type: c
        for c in db.scalars(select(Channel).filter_by(business_id=b.id)).all()
    }
    events_by_channel = {}
    if m.role in ("owner", "admin") and channels:
        rows = db.scalars(
            select(ChannelEvent)
            .filter_by(business_id=b.id)
            .order_by(ChannelEvent.created_at.desc())
            .limit(20)
        ).all()
        for ev in rows:
            events_by_channel.setdefault(ev.channel_id, []).append(
                dict(
                    id=ev.id,
                    event_type=ev.event_type,
                    status=ev.status,
                    detail=ev.detail,
                    at=_stamp(ev.created_at),
                )
            )
    wa = channels.get("whatsapp")
    ig = channels.get("instagram")
    return dict(
        website=dict(
            type="website",
            status=widget_status,
            enabled=bool(widget and widget.config.get("enabled")),
            display_identifier=", ".join(widget.verified) if widget else "",
            bot_id=widget.id if widget and m.role in ("owner", "admin") else None,
        ),
        whatsapp=_channel_view(
            wa, "whatsapp", m.role, events_by_channel.get(wa.id, [])[:8] if wa else []
        ),
        instagram=_channel_view(
            ig, "instagram", m.role, events_by_channel.get(ig.id, [])[:8] if ig else []
        ),
    )


@router.get("/whatsapp/oauth-url")
def whatsapp_oauth_url(
    redirect_uri: str = Query("", max_length=300),
    db=dbdep,
    ctx=Depends(tenant),
):
    b, m = ctx
    require(m, "owner", "admin")
    billing.require_feature(db, b.id, "whatsapp")
    if not settings.meta_app_id or not settings.meta_app_secret:
        raise HTTPException(
            409,
            "Meta App credentials (META_APP_ID, META_APP_SECRET) are not configured on the server.",
        )
    target = redirect_uri or (settings.origin.rstrip("/") + "/#channels")
    state = jwt.encode(
        {
            "sub": m.user_id,
            "bid": b.id,
            "kind": "whatsapp_oauth",
            "exp": int(time.time()) + 600,
        },
        settings.secret_key,
        algorithm="HS256",
    )
    params = {
        "client_id": settings.meta_app_id,
        "redirect_uri": target,
        "state": state,
        "response_type": "code",
        "scope": "whatsapp_business_management,whatsapp_business_messaging",
    }
    if settings.whatsapp_config_id:
        params["config_id"] = settings.whatsapp_config_id
        params["override_default_response_type"] = "true"
    version = (settings.meta_graph_version or "v21.0").strip("/")
    return {
        "url": f"https://www.facebook.com/{version}/dialog/oauth?" + urlencode(params),
        "state": state,
    }


class WhatsAppConnect(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    waba_id: str = Field(min_length=3, max_length=120)
    phone_number_id: str = Field(min_length=3, max_length=120)
    access_token: str = Field(default="", max_length=2000)
    code: str = Field(default="", max_length=2000)
    redirect_uri: str = Field(default="", max_length=300)
    verify_token: str = Field(default="", max_length=120)
    app_secret: str = Field(default="", max_length=200)
    enabled: bool = True


@router.post("/whatsapp/connect")
def connect_whatsapp(data: WhatsAppConnect, ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner", "admin")
    billing.require_feature(db, b.id, "whatsapp")
    if not data.access_token and not data.code:
        raise HTTPException(
            422, "Provide an official Meta access token or an OAuth authorization code."
        )
    conflict = db.scalar(
        select(Channel)
        .join(Business)
        .where(
            Channel.type == "whatsapp",
            Channel.external_phone_id == data.phone_number_id,
            Channel.business_id != b.id,
            Channel.status == "connected",
            Business.deleted_at.is_(None),
        )
    )
    if conflict:
        raise HTTPException(
            409, "This WhatsApp phone number ID is already connected to another business."
        )

    ch = db.scalar(
        select(Channel)
        .filter_by(business_id=b.id, type="whatsapp")
        .with_for_update()
    )
    try:
        token = (
            whatsapp.exchange_code(data.code, data.redirect_uri or None)
            if data.code
            else data.access_token
        )
        verified = whatsapp.verify_phone_number(data.phone_number_id, token)
    except whatsapp.MetaAPIError as exc:
        if ch:
            cfg = dict(ch.config or {})
            cfg["last_error"] = exc.detail
            ch.config = cfg
            ch.status = "error"
            db.add(
                ChannelEvent(
                    business_id=b.id,
                    channel_id=ch.id,
                    event_type="connect_failed",
                    status="error",
                    detail=exc.detail,
                )
            )
            db.commit()
        raise HTTPException(exc.status, exc.detail) from None

    if not ch:
        ch = Channel(business_id=b.id, type="whatsapp", config={})
        db.add(ch)
        db.flush()

    cfg = dict(ch.config or {})
    if data.verify_token:
        cfg["verify_token_digest"] = digest(data.verify_token)
    cfg["verified_name"] = verified["verified_name"]
    cfg["quality_rating"] = verified["quality_rating"]
    cfg["last_error"] = ""
    cfg["last_event_at"] = _stamp(now())

    ch.name = verified["verified_name"] or "WhatsApp Business"
    ch.external_account_id = data.waba_id
    ch.external_phone_id = data.phone_number_id
    ch.display_identifier = verified["display_phone_number"]
    ch.status = "connected"
    ch.enabled = data.enabled
    ch.config = cfg

    cred = db.scalar(
        select(ChannelCredential)
        .filter_by(business_id=b.id, channel_id=ch.id)
        .with_for_update()
    )
    if not cred:
        cred = ChannelCredential(business_id=b.id, channel_id=ch.id)
        db.add(cred)
    cred.encrypted_access_token = encrypt_secret(token)
    if data.app_secret:
        cred.encrypted_app_secret = encrypt_secret(data.app_secret)
    cred.scopes = ["whatsapp_business_management", "whatsapp_business_messaging"]

    db.add(
        ChannelEvent(
            business_id=b.id,
            channel_id=ch.id,
            event_type="connected",
            external_id=data.phone_number_id,
            status="ok",
            detail=f"Verified {verified['display_phone_number']}",
        )
    )
    db.add(Audit(actor=m.user_id, business_id=b.id, action="channel.whatsapp.connected"))
    db.commit()
    return _channel_view(ch, "whatsapp", m.role)


class ToggleChannel(BaseModel):
    enabled: bool


@router.post("/whatsapp/toggle")
def toggle_whatsapp(data: ToggleChannel, ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner", "admin")
    if data.enabled:
        billing.require_feature(db, b.id, "whatsapp")
    ch = db.scalar(
        select(Channel).filter_by(business_id=b.id, type="whatsapp").with_for_update()
    )
    if not ch or ch.status != "connected":
        raise HTTPException(409, "Connect WhatsApp Business before changing its state.")
    ch.enabled = data.enabled
    db.add(
        Audit(
            actor=m.user_id,
            business_id=b.id,
            action="channel.whatsapp." + ("enabled" if data.enabled else "paused"),
        )
    )
    db.commit()
    return _channel_view(ch, "whatsapp", m.role)


@router.post("/whatsapp/disconnect")
def disconnect_whatsapp(ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner", "admin")
    ch = db.scalar(
        select(Channel).filter_by(business_id=b.id, type="whatsapp").with_for_update()
    )
    if not ch:
        return _channel_view(None, "whatsapp", m.role)
    cred = db.scalar(
        select(ChannelCredential).filter_by(business_id=b.id, channel_id=ch.id)
    )
    if cred:
        db.delete(cred)
    ch.status = "disconnected"
    ch.enabled = False
    db.add(
        ChannelEvent(
            business_id=b.id,
            channel_id=ch.id,
            event_type="disconnected",
            status="ok",
            detail="Disconnected by team member",
        )
    )
    db.add(
        Audit(actor=m.user_id, business_id=b.id, action="channel.whatsapp.disconnected")
    )
    db.commit()
    return _channel_view(ch, "whatsapp", m.role)


@router.get("/instagram/oauth-url")
def instagram_oauth_url(
    redirect_uri: str = Query("", max_length=300),
    db=dbdep,
    ctx=Depends(tenant),
):
    b, m = ctx
    require(m, "owner", "admin")
    billing.require_feature(db, b.id, "instagram")
    if not settings.meta_app_id or not settings.meta_app_secret:
        raise HTTPException(
            409,
            "Meta App credentials (META_APP_ID, META_APP_SECRET) are not configured on the server.",
        )
    target = redirect_uri or (settings.origin.rstrip("/") + "/#channels")
    state = jwt.encode(
        {
            "sub": m.user_id,
            "bid": b.id,
            "kind": "instagram_oauth",
            "exp": int(time.time()) + 600,
        },
        settings.secret_key,
        algorithm="HS256",
    )
    params = {
        "client_id": settings.meta_app_id,
        "redirect_uri": target,
        "state": state,
        "response_type": "code",
        "scope": "instagram_basic,instagram_manage_messages,pages_show_list,pages_messaging,pages_manage_metadata",
    }
    version = (settings.meta_graph_version or "v21.0").strip("/")
    return {
        "url": f"https://www.facebook.com/{version}/dialog/oauth?" + urlencode(params),
        "state": state,
    }


class InstagramConnect(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    ig_account_id: str = Field(min_length=3, max_length=120)
    page_id: str = Field(default="", max_length=120)
    access_token: str = Field(default="", max_length=2000)
    code: str = Field(default="", max_length=2000)
    redirect_uri: str = Field(default="", max_length=300)
    verify_token: str = Field(default="", max_length=120)
    app_secret: str = Field(default="", max_length=200)
    enabled: bool = True


@router.post("/instagram/connect")
def connect_instagram(data: InstagramConnect, ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner", "admin")
    billing.require_feature(db, b.id, "instagram")
    if not data.access_token and not data.code:
        raise HTTPException(
            422, "Provide an official Meta access token or an OAuth authorization code."
        )
    sender_id = data.page_id or data.ig_account_id
    conflict = db.scalar(
        select(Channel)
        .join(Business)
        .where(
            Channel.type == "instagram",
            (Channel.external_account_id == data.ig_account_id)
            | (Channel.external_phone_id == sender_id),
            Channel.business_id != b.id,
            Channel.status == "connected",
            Business.deleted_at.is_(None),
        )
    )
    if conflict:
        raise HTTPException(
            409, "This Instagram Professional account is already connected to another business."
        )

    ch = db.scalar(
        select(Channel)
        .filter_by(business_id=b.id, type="instagram")
        .with_for_update()
    )
    try:
        token = (
            whatsapp.exchange_code(data.code, data.redirect_uri or None)
            if data.code
            else data.access_token
        )
        verified = instagram.verify_account(data.ig_account_id, token)
    except whatsapp.MetaAPIError as exc:
        if ch:
            cfg = dict(ch.config or {})
            cfg["last_error"] = exc.detail
            ch.config = cfg
            ch.status = "error"
            db.add(
                ChannelEvent(
                    business_id=b.id,
                    channel_id=ch.id,
                    event_type="connect_failed",
                    status="error",
                    detail=exc.detail,
                )
            )
            db.commit()
        raise HTTPException(exc.status, exc.detail) from None

    if not ch:
        ch = Channel(business_id=b.id, type="instagram", config={})
        db.add(ch)
        db.flush()

    cfg = dict(ch.config or {})
    if data.verify_token:
        cfg["verify_token_digest"] = digest(data.verify_token)
    cfg["last_error"] = ""
    cfg["last_event_at"] = _stamp(now())

    handle = "@" + verified["username"] if verified["username"] else verified["name"]
    ch.name = verified["name"] or "Instagram Professional"
    ch.external_account_id = data.ig_account_id
    ch.external_phone_id = sender_id
    ch.display_identifier = handle[:120]
    ch.status = "connected"
    ch.enabled = data.enabled
    ch.config = cfg

    cred = db.scalar(
        select(ChannelCredential)
        .filter_by(business_id=b.id, channel_id=ch.id)
        .with_for_update()
    )
    if not cred:
        cred = ChannelCredential(business_id=b.id, channel_id=ch.id)
        db.add(cred)
    cred.encrypted_access_token = encrypt_secret(token)
    if data.app_secret:
        cred.encrypted_app_secret = encrypt_secret(data.app_secret)
    cred.scopes = [
        "instagram_basic",
        "instagram_manage_messages",
        "pages_show_list",
        "pages_messaging",
    ]

    db.add(
        ChannelEvent(
            business_id=b.id,
            channel_id=ch.id,
            event_type="connected",
            external_id=data.ig_account_id,
            status="ok",
            detail=f"Verified {handle}",
        )
    )
    db.add(Audit(actor=m.user_id, business_id=b.id, action="channel.instagram.connected"))
    db.commit()
    return _channel_view(ch, "instagram", m.role)


@router.post("/instagram/toggle")
def toggle_instagram(data: ToggleChannel, ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner", "admin")
    if data.enabled:
        billing.require_feature(db, b.id, "instagram")
    ch = db.scalar(
        select(Channel).filter_by(business_id=b.id, type="instagram").with_for_update()
    )
    if not ch or ch.status != "connected":
        raise HTTPException(409, "Connect an Instagram Professional account first.")
    ch.enabled = data.enabled
    db.add(
        Audit(
            actor=m.user_id,
            business_id=b.id,
            action="channel.instagram." + ("enabled" if data.enabled else "paused"),
        )
    )
    db.commit()
    return _channel_view(ch, "instagram", m.role)


@router.post("/instagram/disconnect")
def disconnect_instagram(ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner", "admin")
    ch = db.scalar(
        select(Channel).filter_by(business_id=b.id, type="instagram").with_for_update()
    )
    if not ch:
        return _channel_view(None, "instagram", m.role)
    cred = db.scalar(
        select(ChannelCredential).filter_by(business_id=b.id, channel_id=ch.id)
    )
    if cred:
        db.delete(cred)
    ch.status = "disconnected"
    ch.enabled = False
    db.add(
        ChannelEvent(
            business_id=b.id,
            channel_id=ch.id,
            event_type="disconnected",
            status="ok",
            detail="Disconnected by team member",
        )
    )
    db.add(
        Audit(actor=m.user_id, business_id=b.id, action="channel.instagram.disconnected")
    )
    db.commit()
    return _channel_view(ch, "instagram", m.role)


def _active_whatsapp_credentials(db, t: Thread):
    billing.require_feature(db, t.business_id, "whatsapp")
    ch = db.scalar(
        select(Channel)
        .join(Business)
        .where(
            Channel.id == t.channel_id,
            Channel.business_id == t.business_id,
            Channel.type == "whatsapp",
            Business.deleted_at.is_(None),
        )
    )
    if not ch or ch.status != "connected":
        raise HTTPException(409, "WhatsApp channel is not connected.")
    cred = db.scalar(
        select(ChannelCredential).filter_by(business_id=t.business_id, channel_id=ch.id)
    )
    if not cred or not cred.encrypted_access_token:
        raise HTTPException(409, "WhatsApp credentials are missing. Reconnect the channel.")
    return ch, decrypt_secret(cred.encrypted_access_token)


def send_whatsapp_reply(db, t: Thread, text: str) -> str:
    if t.expires <= now():
        raise HTTPException(
            409,
            "24-hour WhatsApp customer service window expired. Send an approved template message or wait for a customer reply.",
        )
    ch, token = _active_whatsapp_credentials(db, t)
    try:
        wamid = whatsapp.send_text_message(
            ch.external_phone_id, token, t.external_thread_id, text
        )
    except whatsapp.MetaAPIError as exc:
        cfg = dict(ch.config or {})
        cfg["last_error"] = exc.detail
        ch.config = cfg
        db.add(
            ChannelEvent(
                business_id=t.business_id,
                channel_id=ch.id,
                event_type="send_failed",
                external_id=t.external_thread_id or "",
                status="error",
                detail=exc.detail,
            )
        )
        db.commit()
        raise HTTPException(exc.status, exc.detail) from None
    cfg = dict(ch.config or {})
    cfg["last_event_at"] = _stamp(now())
    cfg["last_error"] = ""
    ch.config = cfg
    return wamid


def send_whatsapp_template(
    db, t: Thread, template_name: str, language_code: str = "en_US", components=None
) -> str:
    ch, token = _active_whatsapp_credentials(db, t)
    try:
        wamid = whatsapp.send_template_message(
            ch.external_phone_id,
            token,
            t.external_thread_id,
            template_name,
            language_code,
            components,
        )
    except whatsapp.MetaAPIError as exc:
        db.add(
            ChannelEvent(
                business_id=t.business_id,
                channel_id=ch.id,
                event_type="template_failed",
                external_id=t.external_thread_id or "",
                status="error",
                detail=exc.detail,
            )
        )
        db.commit()
        raise HTTPException(exc.status, exc.detail) from None
    return wamid


def _matches_verify_token(db, channel_type: str, token: str) -> bool:
    if not token:
        return False
    global_token = (
        settings.whatsapp_verify_token
        if channel_type == "whatsapp"
        else settings.instagram_verify_token
    )
    if global_token and hmac.compare_digest(global_token, token):
        return True
    token_hash = digest(token)
    rows = db.scalars(select(Channel).filter_by(type=channel_type)).all()
    for ch in rows:
        expected = (ch.config or {}).get("verify_token_digest", "")
        if expected and hmac.compare_digest(expected, token_hash):
            return True
    return False


@webhooks.get("/whatsapp", response_class=PlainTextResponse)
def verify_whatsapp_webhook(
    hub_mode: str = Query("", alias="hub.mode"),
    hub_verify_token: str = Query("", alias="hub.verify_token"),
    hub_challenge: str = Query("", alias="hub.challenge"),
    db=dbdep,
):
    if hub_mode == "subscribe" and hub_challenge and _matches_verify_token(
        db, "whatsapp", hub_verify_token
    ):
        return hub_challenge
    raise HTTPException(403, "Webhook verification failed.")


def _record_webhook_once(db, provider: str, event_key: str, business_id: str | None, payload: dict) -> bool:
    if db.scalar(select(WebhookEvent.id).filter_by(event_key=event_key)):
        return False
    db.add(
        WebhookEvent(
            provider=provider,
            event_key=event_key,
            business_id=business_id,
            status="processed",
            payload=payload,
        )
    )
    try:
        db.flush()
        return True
    except IntegrityError:
        db.rollback()
        return False


def _extract_whatsapp_text(msg: dict) -> tuple[str, str | None, str | None, bool]:
    mtype = msg.get("type") or "unknown"
    if mtype == "text":
        body = ((msg.get("text") or {}).get("body") or "").strip()
        return body, None, None, bool(body)
    if mtype == "button":
        body = ((msg.get("button") or {}).get("text") or "").strip()
        return body, None, None, bool(body)
    if mtype == "interactive":
        inter = msg.get("interactive") or {}
        reply = inter.get("button_reply") or inter.get("list_reply") or {}
        body = (reply.get("title") or "").strip()
        return body, None, None, bool(body)
    if mtype in ("image", "document", "audio", "video"):
        media = msg.get(mtype) or {}
        caption = (media.get("caption") or "").strip()
        media_id = str(media.get("id") or "") or None
        label = f"[{mtype.capitalize()} attachment]"
        text = f"{caption}\n{label}".strip() if caption else label
        return text, mtype, media_id, bool(caption)
    return f"[Unsupported {mtype} message]", mtype, None, False


def _verify_channel_signature(db, raw_body: bytes, signature: str | None, channels: list[Channel]) -> None:
    secrets_to_try = []
    for ch in channels:
        cred = db.scalar(
            select(ChannelCredential).filter_by(business_id=ch.business_id, channel_id=ch.id)
        )
        if cred and cred.encrypted_app_secret:
            secrets_to_try.append(decrypt_secret(cred.encrypted_app_secret))
    if settings.meta_app_secret:
        secrets_to_try.append(settings.meta_app_secret)
    if not secrets_to_try:
        raise HTTPException(503, "Meta app secret is not configured.")
    if not any(verify_meta_signature(raw_body, signature, s) for s in secrets_to_try if s):
        raise HTTPException(403, "Invalid webhook signature.")


@webhooks.post("/whatsapp")
async def whatsapp_webhook(request: Request, db=dbdep):
    raw_body = await request.body()
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload.") from None
    if not isinstance(payload, dict) or payload.get("object") != "whatsapp_business_account":
        raise HTTPException(400, "Unexpected WhatsApp webhook payload.")

    entries = payload.get("entry") or []
    phone_ids = {
        str(((ch_obj.get("value") or {}).get("metadata") or {}).get("phone_number_id") or "")
        for entry in entries
        if isinstance(entry, dict)
        for ch_obj in (entry.get("changes") or [])
        if isinstance(ch_obj, dict)
    } - {""}
    matched_channels = (
        db.scalars(
            select(Channel)
            .join(Business)
            .where(
                Channel.type == "whatsapp",
                Channel.external_phone_id.in_(phone_ids),
                Business.deleted_at.is_(None),
                Business.suspended_at.is_(None),
            )
        ).all()
        if phone_ids
        else []
    )
    _verify_channel_signature(
        db, raw_body, request.headers.get("x-hub-signature-256"), matched_channels
    )
    by_phone = {c.external_phone_id: c for c in matched_channels if billing.has_feature(db, c.business_id, "whatsapp")}

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict) or change.get("field") != "messages":
                continue
            value = change.get("value") or {}
            metadata = value.get("metadata") or {}
            phone_id = str(metadata.get("phone_number_id") or "")
            ch = by_phone.get(phone_id)
            if not ch:
                continue
            cfg = dict(ch.config or {})
            cfg["last_event_at"] = _stamp(now())
            ch.config = cfg

            for st in value.get("statuses") or []:
                msg_id = str(st.get("id") or "")
                status_val = str(st.get("status") or "")
                ts = str(st.get("timestamp") or "")
                if not msg_id or not status_val:
                    continue
                if not _record_webhook_once(
                    db, "whatsapp", f"wa:status:{msg_id}:{status_val}:{ts}", ch.business_id, st
                ):
                    continue
                msg_row = db.scalar(
                    select(Message).filter_by(
                        business_id=ch.business_id, external_message_id=msg_id
                    )
                )
                if msg_row:
                    msg_row.delivery_status = status_val[:24]
                    if status_val == "failed":
                        errs = st.get("errors") or []
                        err_text = (
                            (errs[0].get("message") or errs[0].get("title") or "Delivery failed")
                            if errs and isinstance(errs[0], dict)
                            else "Delivery failed"
                        )
                        msg_row.status_error = str(err_text)[:300]
                        db.add(
                            ChannelEvent(
                                business_id=ch.business_id,
                                channel_id=ch.id,
                                event_type="delivery_failed",
                                external_id=msg_id,
                                status="error",
                                detail=msg_row.status_error,
                            )
                        )
                    db.commit()
                    notify(ch.business_id, msg_row.conversation_id)
                else:
                    db.commit()

            profiles = {
                str(c.get("wa_id") or ""): ((c.get("profile") or {}).get("name") or "")
                for c in (value.get("contacts") or [])
                if isinstance(c, dict)
            }

            for incoming in value.get("messages") or []:
                msg_id = str(incoming.get("id") or "")
                wa_id = str(incoming.get("from") or "")
                if not msg_id or not wa_id:
                    continue
                if not _record_webhook_once(
                    db, "whatsapp", f"wa:msg:{msg_id}", ch.business_id, incoming
                ):
                    continue

                text, media_type, media_id, answerable = _extract_whatsapp_text(incoming)
                if not text:
                    db.commit()
                    continue

                t = db.scalar(
                    select(Thread)
                    .filter_by(
                        business_id=ch.business_id,
                        channel="whatsapp",
                        external_thread_id=wa_id,
                    )
                    .with_for_update()
                )
                if not t:
                    t = Thread(
                        business_id=ch.business_id,
                        channel_id=ch.id,
                        external_thread_id=wa_id,
                        origin=ch.display_identifier or phone_id,
                        channel="whatsapp",
                        contact=wa_id,
                        expires=now() + timedelta(hours=24),
                        last_customer_at=now(),
                    )
                    db.add(t)
                    db.flush()
                else:
                    t.closed = False
                    t.expires = now() + timedelta(hours=24)
                    t.last_customer_at = now()

                contact = contact_for(db, t)
                if profiles.get(wa_id) and not contact.name:
                    contact.name = str(profiles[wa_id])[:120]
                if not contact.phone:
                    contact.phone = wa_id[:40]

                msg_obj = append(db, t, "visitor", text, author=contact.name or wa_id)
                msg_obj.external_message_id = msg_id
                msg_obj.delivery_status = "received"
                msg_obj.media_type = media_type
                msg_obj.media_id = media_id
                if t.sequence == 1:
                    notifications.push(
                        db,
                        ch.business_id,
                        "new_conversation",
                        "New WhatsApp conversation",
                        text[:140],
                        link=f"#inbox/{t.id}",
                    )
                crm.capture_lead_from_message(
                    db, ch.business_id, t, text, contact, source="ai"
                )

                prefs = ai.config(db, ch.business_id)
                recent = (
                    t.history
                    if t.updated_at and t.updated_at > now() - timedelta(minutes=30)
                    else []
                )
                if not prefs.enabled or not ch.enabled or ch.status != "connected":
                    t.handoff = True
                elif not t.handoff:
                    allowed, _ = billing.check_ai_quota(db, ch.business_id)
                    if not allowed:
                        t.handoff = True
                if not answerable:
                    t.handoff = True
                should_reply = not t.handoff and not t.closed and answerable
                t.pending = msg_id[:36] if should_reply else None
                commit_event(db, t)
                if not should_reply:
                    continue

                cred = db.scalar(
                    select(ChannelCredential).filter_by(
                        business_id=ch.business_id, channel_id=ch.id
                    )
                )
                token = (
                    decrypt_secret(cred.encrypted_access_token)
                    if cred and cred.encrypted_access_token
                    else ""
                )
                error = None
                with gemini.accounting() as calls:
                    try:
                        result = rag.answer(db, ch.business_id, prefs, text, recent)
                    except gemini.ServiceError as exc:
                        error = exc
                    t = db.scalar(
                        select(Thread)
                        .where(Thread.id == t.id, Thread.business_id == ch.business_id)
                        .with_for_update()
                        .execution_options(populate_existing=True)
                    )
                    if not t:
                        continue
                    cancelled = t.pending != msg_id[:36] or t.handoff or t.closed
                    if not cancelled and not error:
                        try:
                            ai.check_current(db, ch.business_id, prefs, result)
                        except gemini.ServiceError as exc:
                            error = exc
                    outcome = (
                        "cancelled"
                        if cancelled
                        else "error"
                        if error
                        else result["outcome"]
                    )
                    log = Usage(
                        id=uid(),
                        business_id=ch.business_id,
                        outcome="whatsapp_" + outcome,
                        calls=calls,
                    )
                    db.add(log)
                    if not cancelled:
                        t.pending = None
                        if not billing.check_ai_quota(db, ch.business_id, lock=True, channel="whatsapp")[0]:
                            t.handoff = True
                            log.outcome = "whatsapp_quota_blocked"
                        elif error or not token:
                            t.handoff = True
                            db.add(
                                ChannelEvent(
                                    business_id=ch.business_id,
                                    channel_id=ch.id,
                                    event_type="ai_fallback_handoff",
                                    external_id=wa_id,
                                    status="error",
                                    detail=str(error) if error else "Missing channel token",
                                )
                            )
                        else:
                            try:
                                out_id = whatsapp.send_text_message(
                                    ch.external_phone_id, token, wa_id, result["answer"]
                                )
                                out_msg = append(db, t, "assistant", result["answer"], usage=log.id)
                                out_msg.external_message_id = out_id
                                out_msg.delivery_status = "sent"
                                billing.record_ai_reply_usage(db, ch.business_id)
                                if result["outcome"] == "answered":
                                    t.history = (
                                        recent
                                        + [
                                            dict(
                                                question=text,
                                                answer=result["answer"],
                                                chunks=[
                                                    r["chunk_id"]
                                                    for r in result["references"]
                                                ],
                                            )
                                        ]
                                    )[-4:]
                                elif result["outcome"] in ("unanswered", "no_indexed_sources"):
                                    crm.record_unanswered(
                                        db, ch.business_id, t.id, "whatsapp", text
                                    )
                            except whatsapp.MetaAPIError as exc:
                                t.handoff = True
                                cfg = dict(ch.config or {})
                                cfg["last_error"] = exc.detail
                                ch.config = cfg
                                notifications.push(
                                    db,
                                    ch.business_id,
                                    "failed_message",
                                    "WhatsApp reply failed",
                                    exc.detail,
                                    link=f"#inbox/{t.id}",
                                )
                                db.add(
                                    ChannelEvent(
                                        business_id=ch.business_id,
                                        channel_id=ch.id,
                                        event_type="send_failed",
                                        external_id=wa_id,
                                        status="error",
                                        detail=exc.detail,
                                    )
                                )
                    commit_event(db, t)

    return {"ok": True}


def _active_instagram_credentials(db, t: Thread):
    billing.require_feature(db, t.business_id, "instagram")
    ch = db.scalar(
        select(Channel)
        .join(Business)
        .where(
            Channel.id == t.channel_id,
            Channel.business_id == t.business_id,
            Channel.type == "instagram",
            Business.deleted_at.is_(None),
        )
    )
    if not ch or ch.status != "connected":
        raise HTTPException(409, "Instagram channel is not connected.")
    cred = db.scalar(
        select(ChannelCredential).filter_by(business_id=t.business_id, channel_id=ch.id)
    )
    if not cred or not cred.encrypted_access_token:
        raise HTTPException(409, "Instagram credentials are missing. Reconnect the account.")
    return ch, decrypt_secret(cred.encrypted_access_token)


def send_instagram_reply(db, t: Thread, text: str) -> str:
    if t.expires <= now():
        raise HTTPException(
            409,
            "24-hour Instagram messaging window expired. Wait for the customer to send a new message.",
        )
    ch, token = _active_instagram_credentials(db, t)
    target = ch.external_phone_id or ch.external_account_id
    try:
        mid = instagram.send_dm(target, token, t.external_thread_id, text)
    except whatsapp.MetaAPIError as exc:
        cfg = dict(ch.config or {})
        cfg["last_error"] = exc.detail
        ch.config = cfg
        db.add(
            ChannelEvent(
                business_id=t.business_id,
                channel_id=ch.id,
                event_type="send_failed",
                external_id=t.external_thread_id or "",
                status="error",
                detail=exc.detail,
            )
        )
        db.commit()
        raise HTTPException(exc.status, exc.detail) from None
    cfg = dict(ch.config or {})
    cfg["last_event_at"] = _stamp(now())
    cfg["last_error"] = ""
    ch.config = cfg
    return mid


@webhooks.get("/instagram", response_class=PlainTextResponse)
def verify_instagram_webhook(
    hub_mode: str = Query("", alias="hub.mode"),
    hub_verify_token: str = Query("", alias="hub.verify_token"),
    hub_challenge: str = Query("", alias="hub.challenge"),
    db=dbdep,
):
    if hub_mode == "subscribe" and hub_challenge and _matches_verify_token(
        db, "instagram", hub_verify_token
    ):
        return hub_challenge
    raise HTTPException(403, "Webhook verification failed.")


@webhooks.post("/instagram")
async def instagram_webhook(request: Request, db=dbdep):
    raw_body = await request.body()
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON payload.") from None
    if not isinstance(payload, dict) or payload.get("object") != "instagram":
        raise HTTPException(400, "Unexpected Instagram webhook payload.")

    entries = payload.get("entry") or []
    account_ids = {
        str(entry.get("id") or "")
        for entry in entries
        if isinstance(entry, dict)
    } - {""}
    matched_channels = (
        db.scalars(
            select(Channel)
            .join(Business)
            .where(
                Channel.type == "instagram",
                (Channel.external_account_id.in_(account_ids))
                | (Channel.external_phone_id.in_(account_ids)),
                Business.deleted_at.is_(None),
                Business.suspended_at.is_(None),
            )
        ).all()
        if account_ids
        else []
    )
    _verify_channel_signature(
        db, raw_body, request.headers.get("x-hub-signature-256"), matched_channels
    )
    by_id = {}
    for c in matched_channels:
        if not billing.has_feature(db, c.business_id, "instagram"):
            continue
        if c.external_account_id:
            by_id[c.external_account_id] = c
        if c.external_phone_id:
            by_id[c.external_phone_id] = c

    for entry in entries:
        if not isinstance(entry, dict):
            continue
        ch = by_id.get(str(entry.get("id") or ""))
        if not ch:
            continue
        cfg = dict(ch.config or {})
        cfg["last_event_at"] = _stamp(now())
        ch.config = cfg

        for event in entry.get("messaging") or []:
            if not isinstance(event, dict):
                continue
            sender_id = str((event.get("sender") or {}).get("id") or "")
            if not sender_id:
                continue

            if "read" in event:
                wm = str((event.get("read") or {}).get("watermark") or "")
                if _record_webhook_once(
                    db, "instagram", f"ig:read:{ch.id}:{sender_id}:{wm}", ch.business_id, event
                ):
                    t = db.scalar(
                        select(Thread).filter_by(
                            business_id=ch.business_id,
                            channel="instagram",
                            external_thread_id=sender_id,
                        )
                    )
                    if t:
                        unread_out = db.scalars(
                            select(Message).filter(
                                Message.business_id == ch.business_id,
                                Message.conversation_id == t.id,
                                Message.sender != "visitor",
                                Message.delivery_status == "sent",
                            )
                        ).all()
                        for m_row in unread_out:
                            m_row.delivery_status = "read"
                        db.commit()
                        notify(ch.business_id, t.id)
                    else:
                        db.commit()
                continue

            msg = event.get("message")
            if not isinstance(msg, dict) or msg.get("is_echo"):
                continue
            mid = str(msg.get("mid") or "")
            if not mid:
                continue
            if not _record_webhook_once(
                db, "instagram", f"ig:msg:{mid}", ch.business_id, event
            ):
                continue

            raw_text = (msg.get("text") or "").strip()
            attachments = msg.get("attachments") or []
            media_type = None
            if not raw_text and attachments and isinstance(attachments[0], dict):
                media_type = str(attachments[0].get("type") or "media")[:32]
                text = f"[{media_type.capitalize()} attachment]"
                answerable = False
            else:
                text = raw_text
                answerable = bool(raw_text)
            if not text:
                db.commit()
                continue

            t = db.scalar(
                select(Thread)
                .filter_by(
                    business_id=ch.business_id,
                    channel="instagram",
                    external_thread_id=sender_id,
                )
                .with_for_update()
            )
            if not t:
                t = Thread(
                    business_id=ch.business_id,
                    channel_id=ch.id,
                    external_thread_id=sender_id,
                    origin=ch.display_identifier or ch.external_account_id,
                    channel="instagram",
                    contact=sender_id,
                    expires=now() + timedelta(hours=24),
                    last_customer_at=now(),
                )
                db.add(t)
                db.flush()
            else:
                t.closed = False
                t.expires = now() + timedelta(hours=24)
                t.last_customer_at = now()

            contact = contact_for(db, t)
            if not contact.name:
                contact.name = f"Instagram {sender_id[-6:]}"

            msg_obj = append(db, t, "visitor", text, author=contact.name)
            msg_obj.external_message_id = mid
            msg_obj.delivery_status = "received"
            msg_obj.media_type = media_type
            if t.sequence == 1:
                notifications.push(
                    db,
                    ch.business_id,
                    "new_conversation",
                    "New Instagram DM",
                    text[:140],
                    link=f"#inbox/{t.id}",
                )
            crm.capture_lead_from_message(
                db, ch.business_id, t, text, contact, source="ai"
            )

            prefs = ai.config(db, ch.business_id)
            recent = (
                t.history
                if t.updated_at and t.updated_at > now() - timedelta(minutes=30)
                else []
            )
            if not prefs.enabled or not ch.enabled or ch.status != "connected":
                t.handoff = True
            elif not t.handoff:
                allowed, _ = billing.check_ai_quota(db, ch.business_id)
                if not allowed:
                    t.handoff = True
            if not answerable:
                t.handoff = True
            should_reply = not t.handoff and not t.closed and answerable
            t.pending = mid[:36] if should_reply else None
            commit_event(db, t)
            if not should_reply:
                continue

            cred = db.scalar(
                select(ChannelCredential).filter_by(
                    business_id=ch.business_id, channel_id=ch.id
                )
            )
            token = (
                decrypt_secret(cred.encrypted_access_token)
                if cred and cred.encrypted_access_token
                else ""
            )
            error = None
            with gemini.accounting() as calls:
                try:
                    result = rag.answer(db, ch.business_id, prefs, text, recent)
                except gemini.ServiceError as exc:
                    error = exc
                t = db.scalar(
                    select(Thread)
                    .where(Thread.id == t.id, Thread.business_id == ch.business_id)
                    .with_for_update()
                    .execution_options(populate_existing=True)
                )
                if not t:
                    continue
                cancelled = t.pending != mid[:36] or t.handoff or t.closed
                if not cancelled and not error:
                    try:
                        ai.check_current(db, ch.business_id, prefs, result)
                    except gemini.ServiceError as exc:
                        error = exc
                outcome = (
                    "cancelled"
                    if cancelled
                    else "error"
                    if error
                    else result["outcome"]
                )
                log = Usage(
                    id=uid(),
                    business_id=ch.business_id,
                    outcome="instagram_" + outcome,
                    calls=calls,
                )
                db.add(log)
                if not cancelled:
                    t.pending = None
                    if not billing.check_ai_quota(db, ch.business_id, lock=True, channel="instagram")[0]:
                        t.handoff = True
                        log.outcome = "instagram_quota_blocked"
                    elif error or not token:
                        t.handoff = True
                        db.add(
                            ChannelEvent(
                                business_id=ch.business_id,
                                channel_id=ch.id,
                                event_type="ai_fallback_handoff",
                                external_id=sender_id,
                                status="error",
                                detail=str(error) if error else "Missing channel token",
                            )
                        )
                    else:
                        try:
                            target = ch.external_phone_id or ch.external_account_id
                            out_id = instagram.send_dm(
                                target, token, sender_id, result["answer"]
                            )
                            out_msg = append(
                                db, t, "assistant", result["answer"], usage=log.id
                            )
                            out_msg.external_message_id = out_id
                            out_msg.delivery_status = "sent"
                            billing.record_ai_reply_usage(db, ch.business_id)
                            if result["outcome"] == "answered":
                                t.history = (
                                    recent
                                    + [
                                        dict(
                                            question=text,
                                            answer=result["answer"],
                                            chunks=[
                                                r["chunk_id"]
                                                for r in result["references"]
                                            ],
                                        )
                                    ]
                                )[-4:]
                            elif result["outcome"] in ("unanswered", "no_indexed_sources"):
                                crm.record_unanswered(
                                    db, ch.business_id, t.id, "instagram", text
                                )
                        except whatsapp.MetaAPIError as exc:
                            t.handoff = True
                            cfg = dict(ch.config or {})
                            cfg["last_error"] = exc.detail
                            ch.config = cfg
                            notifications.push(
                                db,
                                ch.business_id,
                                "failed_message",
                                "Instagram DM reply failed",
                                exc.detail,
                                link=f"#inbox/{t.id}",
                            )
                            db.add(
                                ChannelEvent(
                                    business_id=ch.business_id,
                                    channel_id=ch.id,
                                    event_type="send_failed",
                                    external_id=sender_id,
                                    status="error",
                                    detail=exc.detail,
                                )
                            )
                commit_event(db, t)

    return {"ok": True}
