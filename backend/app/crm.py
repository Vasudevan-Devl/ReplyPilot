"""CRM leads, lead pipeline, unanswered questions, and FAQ management."""

import csv
import hashlib
import io
import re
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import or_, select
from . import notifications
from .auth import auth, dbdep
from .businesses import require, tenant
from .crm_models import FAQ, Lead, LeadActivity, UnansweredQuestion
from .inbox_models import Contact
from .knowledge_models import Source
from .models import Audit, Member, User
from .widget_models import Thread

router = APIRouter()

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-()]{7,16}\d)")
BUDGET_RE = re.compile(
    r"(?:(?:inr|rs\.?|₹|\$|usd)\s?\d[\d,]*(?:\.\d+)?|\d[\d,]+\s?(?:inr|rs|rupees|dollars))",
    re.I,
)
LEAD_INTENT_RE = re.compile(
    r"\b(?:quote|pricing|price|cost|buy|purchase|order|book|demo|interested|hire|plan|discount|bulk|wholesale)\b|விலை|வாங்க",
    re.I,
)


def _stamp(dt):
    return dt.isoformat() + "Z" if dt else None


def _lead_view(row: Lead) -> dict:
    return {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "contact_id": row.contact_id,
        "assigned_to": row.assigned_to,
        "name": row.name,
        "email": row.email,
        "phone": row.phone,
        "channel": row.channel,
        "status": row.status,
        "interested_product": row.interested_product,
        "interested_service": row.interested_service,
        "budget": row.budget,
        "enquiry_details": row.enquiry_details,
        "notes": row.notes,
        "source": row.source,
        "created_at": _stamp(row.created_at),
        "updated_at": _stamp(row.updated_at),
    }


def capture_lead_from_message(
    db,
    business_id: str,
    thread: Thread,
    text: str,
    contact: Contact | None = None,
    source: str = "ai",
) -> Lead | None:
    """Extract only details literally present in the customer's message."""
    email_match = EMAIL_RE.search(text or "")
    phone_match = PHONE_RE.search(text or "")
    budget_match = BUDGET_RE.search(text or "")
    has_intent = bool(LEAD_INTENT_RE.search(text or ""))
    email = email_match.group(0).lower()[:254] if email_match else ""
    phone = re.sub(r"\s+", " ", phone_match.group(0)).strip()[:40] if phone_match else ""
    budget = budget_match.group(0).strip()[:80] if budget_match else ""

    if not (email or phone or has_intent or source == "handoff"):
        return None

    if contact:
        if email and not contact.email:
            contact.email = email
        if phone and not contact.phone:
            contact.phone = phone

    lead = db.scalar(
        select(Lead)
        .filter_by(business_id=business_id, conversation_id=thread.id)
        .with_for_update()
    )
    created = False
    if not lead:
        lead = Lead(
            business_id=business_id,
            conversation_id=thread.id,
            contact_id=contact.id if contact else None,
            name=(contact.name if contact else "")[:120],
            email=(email or (contact.email if contact else ""))[:254],
            phone=(phone or (contact.phone if contact else ""))[:40],
            channel=thread.channel,
            status="new",
            budget=budget,
            enquiry_details=(text or "")[:1000],
            source=source,
        )
        db.add(lead)
        db.flush()
        db.add(
            LeadActivity(
                business_id=business_id,
                lead_id=lead.id,
                actor="System",
                kind="created",
                detail=f"Captured from {thread.channel} conversation",
            )
        )
        notifications.push(
            db,
            business_id,
            "new_lead",
            "New lead captured",
            f"{lead.name or lead.email or lead.phone or 'Customer'} via {thread.channel}",
            link="#leads",
        )
        created = True
    else:
        if email and not lead.email:
            lead.email = email
        if phone and not lead.phone:
            lead.phone = phone
        if budget and not lead.budget:
            lead.budget = budget
        if contact and contact.name and not lead.name:
            lead.name = contact.name[:120]
        if text and len(lead.enquiry_details) < 800 and text not in lead.enquiry_details:
            lead.enquiry_details = (lead.enquiry_details + "\n" + text).strip()[:1000]
    return lead if created else lead


def save_prechat_lead(
    db, business_id: str, thread: Thread, contact: Contact, name: str, phone: str
) -> Lead:
    """Save pre-chat visitor name and phone into Contact and Lead."""
    clean_name = name.strip()[:120]
    clean_phone = phone.strip()[:40]
    contact.name = clean_name
    contact.phone = clean_phone
    thread.contact = f"{clean_name} · {clean_phone}"[:254]
    lead = db.scalar(
        select(Lead)
        .filter_by(business_id=business_id, conversation_id=thread.id)
        .with_for_update()
    )
    if not lead:
        lead = Lead(
            business_id=business_id,
            conversation_id=thread.id,
            contact_id=contact.id,
            name=clean_name,
            phone=clean_phone,
            channel=thread.channel,
            status="new",
            enquiry_details="Pre-chat visitor registration",
            source="prechat",
        )
        db.add(lead)
        db.flush()
        db.add(
            LeadActivity(
                business_id=business_id,
                lead_id=lead.id,
                actor="Visitor",
                kind="created",
                detail=f"Submitted name and phone ({clean_phone}) before chat",
            )
        )
        notifications.push(
            db,
            business_id,
            "new_lead",
            "New website lead",
            f"{clean_name} ({clean_phone})",
            link="#leads",
        )
    else:
        lead.name = clean_name
        lead.phone = clean_phone
        if not lead.contact_id:
            lead.contact_id = contact.id
    return lead


def record_unanswered(
    db, business_id: str, conversation_id: str | None, channel: str, question: str
) -> UnansweredQuestion:
    q_text = (question or "").strip()[:1200]
    existing = db.scalar(
        select(UnansweredQuestion).filter_by(
            business_id=business_id,
            conversation_id=conversation_id,
            status="open",
            question=q_text,
        )
    )
    if existing:
        return existing
    row = UnansweredQuestion(
        business_id=business_id,
        conversation_id=conversation_id,
        channel=channel,
        question=q_text,
        status="open",
    )
    db.add(row)
    notifications.push(
        db,
        business_id,
        "unanswered_question",
        "AI could not answer a question",
        q_text[:180],
        link="#unanswered",
    )
    return row


@router.get("/leads")
def list_leads(
    ctx=Depends(tenant),
    db=dbdep,
    status: str = "",
    q: str = Query("", max_length=120),
    assigned: str = "",
    channel: str = "",
    offset: int = Query(0, ge=0),
):
    b, _ = ctx
    query = select(Lead).where(Lead.business_id == b.id)
    if status in ("new", "contacted", "qualified", "converted", "lost"):
        query = query.where(Lead.status == status)
    if assigned == "none":
        query = query.where(Lead.assigned_to.is_(None))
    elif assigned:
        query = query.where(Lead.assigned_to == assigned)
    if channel:
        query = query.where(Lead.channel == channel)
    if q:
        query = query.where(
            or_(
                *[
                    col.contains(q, autoescape=True)
                    for col in (
                        Lead.name,
                        Lead.email,
                        Lead.phone,
                        Lead.interested_product,
                        Lead.interested_service,
                        Lead.enquiry_details,
                    )
                ]
            )
        )
    rows = db.scalars(
        query.order_by(Lead.updated_at.desc()).offset(offset).limit(51)
    ).all()
    return {"items": [_lead_view(r) for r in rows[:50]], "more": len(rows) > 50}


class LeadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(default="", max_length=120)
    email: EmailStr | Literal[""] = ""
    phone: str = Field(default="", max_length=40)
    channel: str = Field(default="manual", max_length=24)
    status: Literal["new", "contacted", "qualified", "converted", "lost"] = "new"
    interested_product: str = Field(default="", max_length=160)
    interested_service: str = Field(default="", max_length=160)
    budget: str = Field(default="", max_length=80)
    enquiry_details: str = Field(default="", max_length=2000)
    notes: str = Field(default="", max_length=2000)
    conversation_id: UUID | None = None
    assigned_to: UUID | None = None


def _validate_assignee(db, business_id: str, user_id: UUID | None) -> str | None:
    if not user_id:
        return None
    member = db.scalar(
        select(Member)
        .join(User)
        .where(
            Member.business_id == business_id,
            Member.user_id == str(user_id),
            User.active == True,
        )
    )
    if not member:
        raise HTTPException(422, "Assigned user must be an active member of this business.")
    return member.user_id


@router.post("/leads", status_code=201)
def create_lead(data: LeadCreate, ctx=Depends(tenant), user: User = auth, db=dbdep):
    b, m = ctx
    if not any(
        [
            data.name,
            data.email,
            data.phone,
            data.interested_product,
            data.interested_service,
            data.enquiry_details,
        ]
    ):
        raise HTTPException(422, "Provide at least a contact detail or enquiry description.")
    conv_id = None
    if data.conversation_id:
        t = db.scalar(
            select(Thread).filter_by(business_id=b.id, id=str(data.conversation_id))
        )
        if not t:
            raise HTTPException(404, "Conversation unavailable.")
        conv_id = t.id
    assignee = _validate_assignee(db, b.id, data.assigned_to)
    lead = Lead(
        business_id=b.id,
        conversation_id=conv_id,
        assigned_to=assignee,
        name=data.name,
        email=data.email,
        phone=data.phone,
        channel=data.channel,
        status=data.status,
        interested_product=data.interested_product,
        interested_service=data.interested_service,
        budget=data.budget,
        enquiry_details=data.enquiry_details,
        notes=data.notes,
        source="manual",
    )
    db.add(lead)
    db.flush()
    db.add(
        LeadActivity(
            business_id=b.id,
            lead_id=lead.id,
            actor=user.name,
            kind="created",
            detail="Created manually",
        )
    )
    db.add(Audit(actor=m.user_id, business_id=b.id, action="lead.created"))
    db.commit()
    return _lead_view(lead)


class LeadUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, max_length=120)
    email: EmailStr | Literal[""] | None = None
    phone: str | None = Field(default=None, max_length=40)
    status: Literal["new", "contacted", "qualified", "converted", "lost"] | None = None
    interested_product: str | None = Field(default=None, max_length=160)
    interested_service: str | None = Field(default=None, max_length=160)
    budget: str | None = Field(default=None, max_length=80)
    enquiry_details: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=2000)
    assigned_to: UUID | None = None


@router.put("/leads/{lead_id}")
def update_lead(
    lead_id: UUID, data: LeadUpdate, ctx=Depends(tenant), user: User = auth, db=dbdep
):
    b, m = ctx
    lead = db.scalar(
        select(Lead).filter_by(business_id=b.id, id=str(lead_id)).with_for_update()
    )
    if not lead:
        raise HTTPException(404, "Lead unavailable.")
    changes = []
    payload = data.model_dump(exclude_unset=True)
    if "assigned_to" in payload:
        new_assignee = _validate_assignee(db, b.id, data.assigned_to)
        if new_assignee != lead.assigned_to:
            lead.assigned_to = new_assignee
            changes.append(("assigned", "Updated lead assignment"))
        payload.pop("assigned_to")
    if "status" in payload and payload["status"] != lead.status:
        changes.append(("status_change", f"{lead.status} → {payload['status']}"))
    for k, v in payload.items():
        if v is not None:
            setattr(lead, k, v)
    for kind, detail in changes:
        db.add(
            LeadActivity(
                business_id=b.id,
                lead_id=lead.id,
                actor=user.name,
                kind=kind,
                detail=detail,
            )
        )
    db.add(Audit(actor=m.user_id, business_id=b.id, action="lead.updated"))
    db.commit()
    return _lead_view(lead)


@router.get("/leads/{lead_id}/activities")
def lead_activities(lead_id: UUID, ctx=Depends(tenant), db=dbdep):
    b, _ = ctx
    lead = db.scalar(select(Lead).filter_by(business_id=b.id, id=str(lead_id)))
    if not lead:
        raise HTTPException(404, "Lead unavailable.")
    rows = db.scalars(
        select(LeadActivity)
        .filter_by(business_id=b.id, lead_id=lead.id)
        .order_by(LeadActivity.created_at.desc())
        .limit(50)
    ).all()
    return [
        {
            "id": r.id,
            "actor": r.actor,
            "kind": r.kind,
            "detail": r.detail,
            "at": _stamp(r.created_at),
        }
        for r in rows
    ]


class LeadNote(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1500, pattern=r"\S")


@router.post("/leads/{lead_id}/notes")
def add_lead_note(
    lead_id: UUID, data: LeadNote, ctx=Depends(tenant), user: User = auth, db=dbdep
):
    b, _ = ctx
    lead = db.scalar(select(Lead).filter_by(business_id=b.id, id=str(lead_id)))
    if not lead:
        raise HTTPException(404, "Lead unavailable.")
    db.add(
        LeadActivity(
            business_id=b.id,
            lead_id=lead.id,
            actor=user.name,
            kind="note",
            detail=data.text,
        )
    )
    db.commit()
    return {"ok": True}


def _csv_safe(val: str) -> str:
    s = str(val or "")
    if s.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + s
    return s


@router.get("/leads/export")
def export_leads(ctx=Depends(tenant), db=dbdep, status: str = ""):
    b, _ = ctx
    query = select(Lead).where(Lead.business_id == b.id)
    if status in ("new", "contacted", "qualified", "converted", "lost"):
        query = query.where(Lead.status == status)
    rows = db.scalars(query.order_by(Lead.created_at.desc())).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "ID",
            "Name",
            "Email",
            "Phone",
            "Channel",
            "Status",
            "Product",
            "Service",
            "Budget",
            "Enquiry",
            "Notes",
            "Source",
            "Created At",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                _csv_safe(r.id),
                _csv_safe(r.name),
                _csv_safe(r.email),
                _csv_safe(r.phone),
                _csv_safe(r.channel),
                _csv_safe(r.status),
                _csv_safe(r.interested_product),
                _csv_safe(r.interested_service),
                _csv_safe(r.budget),
                _csv_safe(r.enquiry_details),
                _csv_safe(r.notes),
                _csv_safe(r.source),
                _stamp(r.created_at),
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="replypilot-leads.csv"'},
    )


@router.get("/unanswered")
def list_unanswered(
    ctx=Depends(tenant),
    db=dbdep,
    status: str = "open",
    offset: int = Query(0, ge=0),
):
    b, _ = ctx
    query = select(UnansweredQuestion).where(UnansweredQuestion.business_id == b.id)
    if status in ("open", "resolved", "dismissed"):
        query = query.where(UnansweredQuestion.status == status)
    rows = db.scalars(
        query.order_by(UnansweredQuestion.created_at.desc()).offset(offset).limit(51)
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "conversation_id": r.conversation_id,
                "channel": r.channel,
                "question": r.question,
                "status": r.status,
                "faq_source_id": r.faq_source_id,
                "resolved_answer": r.resolved_answer,
                "at": _stamp(r.created_at),
            }
            for r in rows[:50]
        ],
        "more": len(rows) > 50,
    }


def _queue_faq_source(db, business_id: str, question: str, answer: str) -> Source:
    content = f"Question: {question}\nAnswer: {answer}"
    fp = hashlib.sha256(("faq:" + content).encode()).hexdigest()
    existing = db.scalar(
        select(Source).filter_by(business_id=business_id, fingerprint=fp)
    )
    if existing:
        existing.status = "Queued"
        existing.attempts = 0
        existing.failure = None
        existing.retry_at = None
        return existing
    src = Source(
        business_id=business_id,
        kind="text",
        title=("FAQ: " + question)[:140],
        content=content,
        fingerprint=fp,
        status="Queued",
    )
    db.add(src)
    db.flush()
    return src


class ResolveQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    answer: str = Field(min_length=1, max_length=3000, pattern=r"\S")


@router.post("/unanswered/{qid}/resolve")
def resolve_unanswered(
    qid: UUID, data: ResolveQuestion, ctx=Depends(tenant), db=dbdep
):
    b, m = ctx
    require(m, "owner", "admin")
    item = db.scalar(
        select(UnansweredQuestion)
        .filter_by(business_id=b.id, id=str(qid))
        .with_for_update()
    )
    if not item:
        raise HTTPException(404, "Unanswered question unavailable.")
    src = _queue_faq_source(db, b.id, item.question, data.answer)
    faq = FAQ(
        business_id=b.id,
        source_id=src.id,
        question=item.question,
        answer=data.answer,
    )
    db.add(faq)
    item.status = "resolved"
    item.faq_source_id = src.id
    item.resolved_answer = data.answer
    db.add(Audit(actor=m.user_id, business_id=b.id, action="unanswered.resolved"))
    db.commit()
    return {"ok": True, "faq_id": faq.id, "source_id": src.id}


@router.post("/unanswered/{qid}/dismiss")
def dismiss_unanswered(qid: UUID, ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner", "admin")
    item = db.scalar(
        select(UnansweredQuestion)
        .filter_by(business_id=b.id, id=str(qid))
        .with_for_update()
    )
    if not item:
        raise HTTPException(404, "Unanswered question unavailable.")
    item.status = "dismissed"
    db.commit()
    return {"ok": True}


@router.get("/faqs")
def list_faqs(ctx=Depends(tenant), db=dbdep):
    b, _ = ctx
    rows = db.scalars(
        select(FAQ).filter_by(business_id=b.id).order_by(FAQ.created_at.desc()).limit(100)
    ).all()
    return [
        {
            "id": r.id,
            "question": r.question,
            "answer": r.answer,
            "source_id": r.source_id,
            "at": _stamp(r.created_at),
        }
        for r in rows
    ]


class FaqCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=2, max_length=500, pattern=r"\S")
    answer: str = Field(min_length=1, max_length=3000, pattern=r"\S")


@router.post("/faqs", status_code=201)
def create_faq(data: FaqCreate, ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner", "admin")
    src = _queue_faq_source(db, b.id, data.question, data.answer)
    faq = FAQ(
        business_id=b.id,
        source_id=src.id,
        question=data.question,
        answer=data.answer,
    )
    db.add(faq)
    db.add(Audit(actor=m.user_id, business_id=b.id, action="faq.created"))
    db.commit()
    return {
        "id": faq.id,
        "question": faq.question,
        "answer": faq.answer,
        "source_id": src.id,
        "at": _stamp(faq.created_at),
    }


@router.delete("/faqs/{fid}")
def delete_faq(fid: UUID, ctx=Depends(tenant), db=dbdep):
    b, m = ctx
    require(m, "owner", "admin")
    faq = db.scalar(select(FAQ).filter_by(business_id=b.id, id=str(fid)))
    if not faq:
        raise HTTPException(404, "FAQ unavailable.")
    db.delete(faq)
    db.commit()
    return {"ok": True}
