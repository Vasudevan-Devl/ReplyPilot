"""Website channel. Public chat requests never depend on dashboard cookies."""

import re, secrets, time
from collections import deque, defaultdict
from datetime import timedelta
from threading import Lock
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID
import dns.resolver
from fastapi import APIRouter, Depends, Request, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator
from sqlalchemy import select
from . import ai, gemini, rag, crm, notifications, billing, robot_avatars
from .ai_models import Usage
from .auth import dbdep, digest
from .businesses import tenant
from .config import settings
from .models import Business, now, uid
from .widget_models import Widget, Thread, Message
from .inbox_models import Contact
from .realtime import notify
from .auth import auth

def contact_for(db,t):
 c=db.scalar(select(Contact).filter_by(business_id=t.business_id,conversation_id=t.id))
 if not c:
  c=Contact(business_id=t.business_id,conversation_id=t.id)
  db.add(c)
 return c

def commit_event(db,t):
 db.commit()
 notify(t.business_id,t.id)

router = APIRouter()
PUBLIC = {
    "/api/v1/chat/" + n
    for n in ("config", "session", "lead", "history", "message", "feedback", "handoff")
}
loopbacks = {"localhost", "127.0.0.1", "::1"}


def local(origin):
    return (
        urlsplit(settings.origin).hostname in loopbacks
        and urlsplit(origin).hostname in loopbacks
    )


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    enabled: bool = False
    origins: list[HttpUrl] = Field(default=[], max_length=20)
    title: str = Field(default="", max_length=80)
    logo: str | None = None
    avatar: str | None = None
    avatar_id: str = Field(default=robot_avatars.DEFAULT_AVATAR_ID, min_length=1, max_length=48)
    avatar_size: Literal["small", "medium", "large"] = "medium"
    avatar_idle_animation: bool = True
    avatar_background: Literal["gradient", "solid", "transparent"] = "gradient"
    color: str = Field(default="#6c63ff", pattern="^#[a-fA-F0-9]{6}$")
    position: Literal["left", "right"] = "right"
    appearance: Literal["light", "dark", "auto"] = "light"
    placeholder: str = Field(default="Ask me anything...", min_length=1, max_length=100)
    welcome: str = Field(default="", max_length=400)
    show_welcome_bubble: bool = True
    welcome_bubble_text: str = Field(default="", max_length=160)
    launcher_text: str = Field(default="", max_length=160)
    suggested_questions: list[str] = Field(default=[], max_length=6)
    prechat: bool = True

    @field_validator("suggested_questions")
    @classmethod
    def clean_suggestions(cls, items):
        out = []
        for q in items:
            s = str(q or "").strip()[:140]
            if s and s not in out:
                out.append(s)
            if len(out) >= 4:
                break
        return out

    @field_validator("origins")
    @classmethod
    def origins_only(cls, items):
        for u in items:
            if (
                u.path != "/"
                or u.username
                or u.password
                or u.query
                or u.fragment
                or len(str(u)) > 300
                or (u.scheme != "https" and not local(str(u)))
            ):
                raise ValueError(
                    "Enter exact HTTPS origins or local development origins only."
                )
        return items

    @field_validator("avatar_id")
    @classmethod
    def valid_avatar_id(cls, v):
        s = str(v or "").strip()
        if not robot_avatars.is_valid_avatar(s):
            raise ValueError("Unsupported 3D robot avatar.")
        return s

    @field_validator("logo", "avatar")
    @classmethod
    def logo_https(cls, v):
        if not v:
            return None
        s = str(v).strip()
        if re.fullmatch(r"/api/v1/businesses/[0-9a-f-]+/media/(logo|avatar)(\?v=\d+)?", s):
            return s
        parts = urlsplit(s)
        if parts.scheme != "https" or not parts.netloc or parts.username or parts.password or len(s) > 300:
            raise ValueError("Use a public HTTPS URL or uploaded image.")
        return s


def view(w):
    aset = getattr(w, "avatar_settings", None) or {}
    merged = (
        Options().model_dump(mode="json")
        | (w.config or {})
        | {
            "avatar_id": (
                w.avatar_id
                if robot_avatars.is_valid_avatar(getattr(w, "avatar_id", None))
                else robot_avatars.DEFAULT_AVATAR_ID
            ),
            "avatar_size": aset.get("size")
            or (w.config or {}).get("avatar_size", "medium"),
            "avatar_idle_animation": (
                aset["idle_animation"]
                if "idle_animation" in aset
                else (w.config or {}).get("avatar_idle_animation", True)
            ),
            "avatar_background": aset.get("background")
            or (w.config or {}).get("avatar_background", "gradient"),
        }
    )
    return dict(
        bot_id=w.id,
        options=merged,
        robot_avatar=robot_avatars.public_avatar_config(w),
        avatars=robot_avatars.list_avatars(),
        verified=w.verified,
        seen=w.seen,
        script=settings.origin + "/widget.js",
    )


@router.get("/channels/website/avatars")
def list_widget_avatars(ctx=ai.scope):
    return {
        "default": robot_avatars.DEFAULT_AVATAR_ID,
        "avatars": robot_avatars.list_avatars(),
    }


@router.get("/channels/website")
def read(ctx=ai.scope, db=dbdep):
    w = db.scalar(select(Widget).filter_by(business_id=ctx[0]))
    return (
        view(w)
        if w
        else dict(
            bot_id=None,
            options=Options().model_dump(mode="json"),
            robot_avatar={
                **robot_avatars.get_avatar(robot_avatars.DEFAULT_AVATAR_ID),
                **robot_avatars.DEFAULT_AVATAR_SETTINGS,
            },
            avatars=robot_avatars.list_avatars(),
            verified=[],
            seen={},
        )
    )


@router.put("/channels/website")
@router.post("/channels/website")
def save(data: Options, ctx=ai.scope, db=dbdep):
    if data.enabled:
        billing.require_feature(db, ctx[0], "website")
    if data.logo and data.enabled:
        billing.require_feature(db, ctx[0], "custom_branding")
    w = db.scalar(select(Widget).filter_by(business_id=ctx[0]).with_for_update())
    if not w:
        w = Widget(business_id=ctx[0], verified=[], seen={})
        db.add(w)
    origins = sorted({str(url).rstrip("/") for url in data.origins})
    w.avatar_id = data.avatar_id
    w.avatar_settings = {
        "size": data.avatar_size,
        "idle_animation": data.avatar_idle_animation,
        "background": data.avatar_background,
    }
    w.config = data.model_dump(mode="json") | dict(origins=origins)
    w.verified = [
        o
        for o in origins
        if local(o) or (urlsplit(o).hostname not in loopbacks and o in w.verified)
    ]
    w.seen = {o: t for o, t in w.seen.items() if o in origins}
    db.commit()
    return view(w)


class Domain(BaseModel):
    origin: str


@router.post("/channels/website/verify")
def verify(data: Domain, ctx=ai.scope, db=dbdep):
    w = db.scalar(select(Widget).filter_by(business_id=ctx[0]).with_for_update())
    if not w or data.origin not in w.config["origins"]:
        raise HTTPException(404, "Unknown website.")
    host = urlsplit(data.origin).hostname
    try:
        records = dns.resolver.resolve("_replypilot." + host + ".", "TXT", lifetime=5)
        if not any(b"".join(r.strings) == w.id.encode() for r in records):
            raise ValueError()
    except (dns.exception.DNSException, ValueError):
        raise HTTPException(422, "Verification record missing. Check DNS and retry.")
    w.verified = sorted(set(w.verified + [data.origin]))
    db.commit()
    return view(w)


buckets = defaultdict(deque)
lock = Lock()


def limit(key, count):
    t = time.monotonic()
    with lock:
        if len(buckets) > 4096:
            for k in list(buckets):
                if not buckets[k] or buckets[k][-1] <= t - 60:
                    del buckets[k]
        q = buckets[key]
        while q and q[0] <= t - 60:
            q.popleft()
        if len(q) >= count:
            raise HTTPException(429, "Too many requests. Wait a minute.")
        q.append(t)


def public(request: Request, bot_id: UUID, db=dbdep):
    origin = request.headers.get("origin")
    w = db.scalar(
        select(Widget)
        .join(Business)
        .where(
            Widget.id == str(bot_id),
            Business.deleted_at.is_(None),
            Business.suspended_at.is_(None),
        )
    )
    if (
        not w
        or not w.config["enabled"]
        or not origin
        or origin not in w.verified
        or (urlsplit(origin).hostname in loopbacks and not local(origin))
    ):
        raise HTTPException(403, "Website not authorized.")
    billing.require_feature(db, w.business_id, "website")
    request.state.widget_origin = origin
    if request.method != "OPTIONS":
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "JSON required.")
        limit((request.client.host, w.id), 90)
        if request.url.path.endswith("/message"):
            limit(("send", request.client.host, w.id), 12)
            limit(("bot", w.id), 120)
    return w, origin


@router.options("/chat/{action}", include_in_schema=False)
def preflight(request: Request, ctx=Depends(public)):
    if (
        request.url.path not in PUBLIC
        or request.headers.get("access-control-request-method") != "POST"
    ):
        raise HTTPException(403)
    return Response(
        status_code=204,
        headers={
            "Access-Control-Allow-Methods": "POST",
            "Access-Control-Allow-Headers": "content-type",
            "Access-Control-Max-Age": "300",
        },
    )


def _default_suggestions(db, bid: str, prefs) -> list[str]:
    from .crm_models import FAQ
    from .knowledge_models import Source

    faq_qs = [
        q.strip()[:140]
        for q in db.scalars(select(FAQ.question).filter_by(business_id=bid).limit(4)).all()
        if q and q.strip()
    ]
    if faq_qs:
        return faq_qs[:4]
    has_indexed = bool(
        db.scalar(
            select(Source.id).filter_by(business_id=bid, status="Indexed").limit(1)
        )
    )
    if not has_indexed:
        return []
    persona = rag.resolve_persona(db, bid, prefs)
    presets = {
        "personal_portfolio": [
            "Tell me about your background and education.",
            "What skills and projects do you have?",
            "How can I contact you?",
        ],
        "ecommerce_store": [
            "What products do you offer?",
            "What is your return policy?",
            "How can I contact your store?",
        ],
        "restaurant": [
            "What food do you serve?",
            "What are your dining hours?",
            "How can I contact you?",
        ],
        "educational_institution": [
            "What courses do you offer?",
            "How do admissions work?",
            "How can I contact the office?",
        ],
        "software_company": [
            "What does your software do?",
            "What pricing or plans do you offer?",
            "How can I reach support?",
        ],
        "healthcare_institution": [
            "What services do you provide?",
            "How can I book an appointment?",
            "What are your visiting hours?",
        ],
        "general_business": [
            "What services do you offer?",
            "Tell me about your business.",
            "How can I contact you?",
        ],
    }
    return presets.get(persona["identity_type"], presets["general_business"])


@router.post("/chat/config")
def details(ctx=Depends(public), db=dbdep):
    w, origin = ctx
    prefs = ai.config(db, w.business_id)
    w.seen = {**w.seen, origin: now().isoformat() + "Z"}
    db.commit()
    custom_qs = [
        str(q).strip()
        for q in (w.config.get("suggested_questions") or [])
        if str(q).strip()
    ][:4]
    suggestions = custom_qs if custom_qs else (_default_suggestions(db, w.business_id, prefs) if prefs.enabled else [])
    bubble_txt = w.config.get("launcher_text") or w.config.get("welcome_bubble_text", "")
    return dict(
        color=w.config["color"],
        position=w.config["position"],
        appearance=w.config.get("appearance", "light"),
        placeholder=w.config["placeholder"],
        logo=w.config.get("logo") if billing.has_feature(db, w.business_id, "custom_branding") else None,
        avatar=w.config.get("avatar") or prefs.avatar or None,
        robot_avatar=robot_avatars.public_avatar_config(w),
        title=w.config["title"] or prefs.name,
        welcome=w.config["welcome"] or prefs.welcome,
        show_welcome_bubble=bool(w.config.get("show_welcome_bubble", True)),
        welcome_bubble_text=bubble_txt,
        suggested_questions=suggestions,
        ai=prefs.enabled,
        prechat=bool(w.config.get("prechat", True)),
    )


class Visitor(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    token: str = Field(min_length=40, max_length=70)


class Prechat(Visitor):
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    phone: str = Field(min_length=6, max_length=40, pattern=r"^[\d+\-\s()]{6,40}$")


class Send(Visitor):
    text: str = Field(min_length=1, max_length=1200)
    request_id: UUID


class Vote(Visitor):
    message_id: UUID
    helpful: bool


class Help(Visitor):
    contact: str = Field(default="", max_length=254)


def find(db, ctx, token, write=False):
    w, origin = ctx
    query = select(Thread).filter_by(
        business_id=w.business_id,
        widget_id=w.id,
        origin=origin,
        token_hash=digest(token),
    )
    t = db.scalar(query.with_for_update() if write else query)
    if not t or t.expires <= now():
        raise HTTPException(401, "Chat expired. Start a new conversation.")
    return t


def transcript(db, t):
    rows = db.scalars(
        select(Message)
        .filter_by(business_id=t.business_id, conversation_id=t.id)
        .order_by(Message.position.desc())
        .limit(80)
    ).all()
    c = db.scalar(
        select(Contact).filter_by(business_id=t.business_id, conversation_id=t.id)
    )
    return dict(
        handoff=t.handoff,closed=t.closed,
        lead_captured=bool(c and c.name and c.phone),
        messages=[
            dict(
                id=r.id,
                sender=r.sender,
                text=r.content,
                at=r.created_at.isoformat() + "Z",
                helpful=r.helpful,
            )
            for r in reversed(rows)
        ],
    )


def append(db, t, role, text, request_id=None, usage=None,author=None):
    t.sequence += 1
    t.updated_at = now()
    msg = Message(
        business_id=t.business_id,
        conversation_id=t.id,
        sender=role,author=author,
        content=text,
        position=t.sequence,
        request_id=request_id,
        usage_id=usage,
    )
    db.add(msg)
    return msg


@router.post("/chat/session")
def open_chat(ctx=Depends(public), db=dbdep):
    w, origin = ctx
    token = secrets.token_urlsafe(36)
    t = Thread(
        business_id=w.business_id,
        widget_id=w.id,
        origin=origin,
        token_hash=digest(token),
        expires=now() + timedelta(days=7),
    )
    db.add(t)
    db.commit()
    return dict(token=token, **transcript(db, t))


@router.post("/chat/history")
def history(data: Visitor, ctx=Depends(public), db=dbdep):
    return transcript(db, find(db, ctx, data.token))


@router.post("/chat/lead")
def prechat_lead(data: Prechat, ctx=Depends(public), db=dbdep):
    t = find(db, ctx, data.token, True)
    contact = contact_for(db, t)
    db.flush()
    crm.save_prechat_lead(db, t.business_id, t, contact, data.name, data.phone)
    t.updated_at = now()
    t.expires = now() + timedelta(days=7)
    commit_event(db, t)
    return transcript(db, t)


@router.post("/chat/message")
def message(data: Send, ctx=Depends(public), db=dbdep):
    t = find(db, ctx, data.token, True)
    rid = str(data.request_id)
    if db.scalar(
        select(Message.id).filter_by(
            conversation_id=t.id, business_id=t.business_id, request_id=rid
        )
    ):
        return transcript(db, t)
    bid = t.business_id
    prefs = ai.config(db, bid)
    recent = t.history if t.updated_at > now() - timedelta(minutes=30) else []
    contact = contact_for(db,t)
    append(db,t,'visitor',data.text,rid)
    if t.sequence == 1:
        notifications.push(db, bid, 'new_conversation', 'New website conversation', data.text[:140], link=f'#inbox/{t.id}')
    crm.capture_lead_from_message(db, bid, t, data.text, contact, source='ai')
    t.closed=False
    t.expires=now()+timedelta(days=7)
    if not prefs.enabled:t.handoff=True
    elif not t.handoff:
        allowed, _ = billing.check_ai_quota(db, bid)
        if not allowed:
            t.handoff = True
    t.pending=None if t.handoff else rid
    commit_event(db,t)
    if t.handoff:return transcript(db,t)
    # Never keep the conversation row locked while a provider is generating.
    error=None
    with gemini.accounting() as calls:
        try:
            result=rag.answer(db,bid,prefs,data.text,recent)
        except gemini.ServiceError as exc:
            error=exc
        t=db.scalar(select(Thread).where(Thread.id==t.id,Thread.business_id==bid).with_for_update().execution_options(populate_existing=True))
        if not t:raise HTTPException(404,'Conversation unavailable.')
        active=db.scalar(select(Widget).join(Business).where(Widget.id==t.widget_id,Business.deleted_at.is_(None),Business.suspended_at.is_(None)).with_for_update().execution_options(populate_existing=True))
        if not active or not active.config['enabled'] or t.origin not in active.verified:raise HTTPException(403,'Website not authorized.')
        cancelled=t.pending!=rid or t.handoff or t.closed
        if not cancelled and not error:
            try:ai.check_current(db,bid,prefs,result)
            except gemini.ServiceError as exc:error=exc
        outcome='cancelled' if cancelled else 'error' if error else result['outcome']
        log=Usage(id=uid(),business_id=bid,outcome='website_'+outcome,calls=calls)
        db.add(log)
        if not cancelled:
            t.pending=None
            if error:
                t.handoff=True
                commit_event(db,t)
                raise HTTPException(error.status,'Message saved. AI unavailable. Your message is with the support team.')
            if not billing.check_ai_quota(db, bid, lock=True, channel="website")[0]:
                log.outcome = "website_quota_blocked"
                t.handoff = True
                commit_event(db,t)
                return transcript(db,t)
            append(db,t,'assistant',result['answer'],usage=log.id)
            billing.record_ai_reply_usage(db, bid)
            if result['outcome']=='answered':
                t.history=(recent+[dict(question=data.text,answer=result['answer'],chunks=[r['chunk_id'] for r in result['references']])])[-4:]
            elif result['outcome'] in ('unanswered', 'no_indexed_sources'):
                crm.record_unanswered(db, bid, t.id, t.channel, data.text)
        commit_event(db,t)
        return transcript(db,t)


@router.post("/chat/feedback")
def feedback(data: Vote, ctx=Depends(public), db=dbdep):
    t = find(db, ctx, data.token)
    m = db.scalar(
        select(Message).filter_by(
            business_id=t.business_id,
            conversation_id=t.id,
            sender="assistant",
            id=str(data.message_id),
        )
    )
    if not m:
        raise HTTPException(404, "Message unavailable.")
    m.helpful = data.helpful
    commit_event(db,t)
    return transcript(db, t)


@router.post("/chat/handoff")
def handoff(data: Help, ctx=Depends(public), db=dbdep):
    t = find(db, ctx, data.token, True)
    t.handoff = True
    t.updated_at = now()
    t.pending=None
    t.closed=False
    contact=contact_for(db,t)
    if data.contact:
        t.contact=data.contact
        if '@' in data.contact:contact.email=data.contact
        elif len(data.contact)<=40:contact.phone=data.contact
    crm.capture_lead_from_message(db, t.business_id, t, data.contact or 'Support requested', contact, source='handoff')
    notifications.push(db, t.business_id, 'handoff_requested', 'Human support requested', data.contact or 'Website visitor requested a human agent.', link=f'#inbox/{t.id}')
    commit_event(db,t)
    return transcript(db, t)


@router.get("/channels/website/conversations")
def conversations(ctx=Depends(tenant), db=dbdep):
    items = db.scalars(
        select(Thread)
        .filter(Thread.business_id == ctx[0].id, Thread.channel == "website", (Thread.sequence > 0) | Thread.handoff)
        .order_by(Thread.updated_at.desc())
        .limit(100)
    )
    return [
        dict(
            id=t.id,
            origin=t.origin,
            contact=t.contact,
            handoff=t.handoff,
            updated=t.updated_at.isoformat() + "Z",
        )
        for t in items
    ]


def team_thread(thread_id: UUID, ctx=Depends(tenant), db=dbdep):
    t = db.scalar(
        select(Thread)
        .filter_by(business_id=ctx[0].id, id=str(thread_id))
        .with_for_update()
    )
    if not t:
        raise HTTPException(404, "Conversation unavailable.")
    return t


def website_thread(t=Depends(team_thread)):
    if t.channel != "website":
        raise HTTPException(404, "Conversation unavailable.")
    return t


@router.get("/channels/website/conversations/{thread_id}")
def team_history(t=Depends(website_thread), db=dbdep):
    return transcript(db, t)


class Reply(BaseModel):
    text: str = Field(min_length=1, max_length=1200, pattern=r"\S")


@router.post("/channels/website/conversations/{thread_id}/reply")
def reply(data: Reply, t=Depends(website_thread), db=dbdep,user=auth):
    if t.expires <= now():
        raise HTTPException(409, "Visitor session expired.")
    t.handoff = True
    t.pending=None
    t.closed=False
    append(db,t,'agent',data.text,author=user.name)
    commit_event(db,t)
    return transcript(db, t)
