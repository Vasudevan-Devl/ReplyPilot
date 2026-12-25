from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import select
from .auth import dbdep
from .businesses import tenant, require
from .ai_models import Assistant, Usage, Conversation, Feedback
from .knowledge_models import Source, Chunk
from .models import now, Audit
from .rag import Preferences, answer, eligible, resolve_persona
from . import vectors, gemini
from .config import settings

router = APIRouter(prefix="/ai")


def owner(ctx=Depends(tenant)):
    b, m = ctx
    require(m, "owner")
    return b.id, m.user_id


scope = Depends(owner)


def config(db, bid):
    row = db.scalar(select(Assistant).filter_by(business_id=bid))
    return Preferences.model_validate(row.config if row else {})


@router.get("/assistant")
def assistant(ctx=scope, db=dbdep):
    return config(db, ctx[0])


@router.put("/assistant")
def save(data: Preferences, ctx=scope, db=dbdep):
    bid, uid = ctx
    if data.allowed_sources:
        ids = set(
            db.scalars(
                select(Source.id).where(
                    Source.business_id == bid, Source.id.in_(data.allowed_sources)
                )
            )
        )
        if ids != set(data.allowed_sources):
            raise HTTPException(422, "Choose sources from this business only.")
    row = db.scalar(select(Assistant).filter_by(business_id=bid).with_for_update())
    if not row:
        row = Assistant(business_id=bid)
        db.add(row)
    row.config = data.model_dump()
    db.add(Audit(actor=uid, business_id=bid, action="assistant.updated"))
    db.commit()
    return data


@router.get("/status")
def status(ctx=scope, db=dbdep):
    bid, _ = ctx
    q = "Unconfigured"
    if settings.qdrant_url:
        try:
            client = vectors.qdrant()
            client.get_collections()
            q = "Reachable"
        except Exception:
            q = "Unreachable"
    missing = [
        key
        for key in ["gemini_api_key", "generation_model", "embedding_model"]
        if not getattr(settings, key)
    ]
    cfg_prefs = config(db, bid)
    return dict(
        qdrant=q,
        gemini=(
            "Missing " + ", ".join(k.upper() for k in missing)
            if missing
            else "Configured · test to verify"
        ),
        eligible_sources=len(db.scalars(eligible(bid, cfg_prefs)).all()),
        threshold=settings.retrieval_threshold,
        resolved_persona=resolve_persona(db, bid, cfg_prefs),
    )


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=1200)
    session_id: str | None = Field(default=None, max_length=36)


class Rating(BaseModel):
    usage_id: str = Field(max_length=36)
    helpful: bool


@router.post("/test")
def playground(data: Question, ctx=scope, db=dbdep):
    bid, uid = ctx
    prefs = config(db, bid)
    if data.session_id:
        session = db.scalar(
            select(Conversation)
            .filter_by(id=data.session_id, business_id=bid, user_id=uid)
            .with_for_update()
        )
        if not session or session.expires <= now():
            raise HTTPException(
                404, "Session expired or unavailable. Start a new conversation."
            )
    else:
        session = Conversation(
            business_id=bid,
            user_id=uid,
            history=[],
            expires=now() + timedelta(minutes=30),
        )
        db.add(session)
        db.flush()
    with gemini.accounting() as calls:
        try:
            result = answer(db, bid, prefs, data.question, session.history)
            check_current(db, bid, prefs, result)
        except gemini.ServiceError as err:
            db.add(
                Usage(
                    business_id=bid,
                    session_id=session.id,
                    outcome="error_" + str(err.status),
                    calls=calls,
                )
            )
            db.commit()
            raise HTTPException(err.status, str(err)) from None
    if result["outcome"] == "answered":
        session.history = (
            session.history
            + [
                dict(
                    question=data.question,
                    answer=result["answer"],
                    chunks=[r["chunk_id"] for r in result["references"]],
                )
            ]
        )[-4:]
    session.expires = now() + timedelta(minutes=30)
    log = Usage(
        business_id=bid, session_id=session.id, outcome=result["outcome"], calls=calls
    )
    db.add(log)
    db.commit()
    return dict(**result, session_id=session.id, usage_id=log.id, usage=calls)


@router.post("/feedback")
def feedback(data: Rating, ctx=scope, db=dbdep):
    bid, uid = ctx
    log = db.scalar(
        select(Usage)
        .join(Conversation)
        .where(
            Usage.business_id == bid,
            Usage.id == data.usage_id,
            Conversation.user_id == uid,
            Conversation.business_id == bid,
        )
        .with_for_update()
    )
    if not log:
        raise HTTPException(404, "Answer unavailable.")
    row = db.scalar(
        select(Feedback).filter_by(business_id=bid, usage_id=log.id, user_id=uid)
    )
    if not row:
        row = Feedback(business_id=bid, user_id=uid, usage_id=log.id)
        db.add(row)
    row.helpful = data.helpful
    db.commit()
    return {"helpful": row.helpful}


def check_current(db, bid, prefs, result):
    if result["retrieval"]:
        # Current reads prevent a concurrently deleted or revoked source from being returned.
        latest = db.scalar(
            select(Assistant)
            .filter_by(business_id=bid)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if prefs != Preferences.model_validate(latest.config if latest else {}):
            raise gemini.ServiceError("Assistant settings changed. Ask again.", 409)
        ids = {h["chunk_id"] for h in result["retrieval"]}
        allowed = eligible(bid, prefs).with_only_columns(Source.id)
        live = set(
            db.scalars(
                select(Chunk.id)
                .join(Source, Source.id == Chunk.source_id)
                .where(
                    Chunk.business_id == bid,
                    Source.business_id == bid,
                    Source.id.in_(allowed),
                    Chunk.id.in_(ids),
                )
                .with_for_update()
            )
        )
        if live != ids:
            raise gemini.ServiceError("Knowledge changed. Ask again.", 409)
