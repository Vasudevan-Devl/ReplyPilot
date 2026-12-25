"""SQL queue. A transaction owns one stage. Disconnecting releases its lock."""

from datetime import timedelta
from time import sleep
from sqlalchemy import select, delete, or_
from .database import Session
from .models import Business, now
from .knowledge_models import Source, Chunk
from .config import settings
from .extraction import crawl, chunks
from . import vectors, notifications
from .gemini import accounting, ServiceError
from .ai_models import Usage

PENDING = "Embedding pending"


def configured():
    return bool(
        settings.qdrant_url and settings.gemini_api_key and settings.embedding_model
    )


def process(db, s):
    if s.status == PENDING:
        vectors.check_store(s)
        rows = db.scalars(
            select(Chunk)
            .filter_by(business_id=s.business_id, source_id=s.id)
            .order_by(Chunk.position)
        ).all()
        if not rows or len(rows) != s.count:
            raise ValueError("Missing chunks")
        vectors.purge(s)
        vectors.index(s, rows)
        s.indexed_model = settings.embedding_model
        s.status = "Indexed"
        notifications.push(
            db,
            s.business_id,
            "knowledge_completed",
            "Knowledge source indexed",
            f"{s.title} ({s.count} chunks) is ready for AI replies.",
            link="#knowledge",
        )
        return
    text = crawl(s.content) if s.kind == "website" else s.content
    if s.vector_store:
        vectors.purge(s)
    db.execute(delete(Chunk).filter_by(source_id=s.id, business_id=s.business_id))
    rows = [
        Chunk(business_id=s.business_id, source_id=s.id, position=i, content=chunk)
        for i, chunk in enumerate(chunks(text))
    ]
    if not rows:
        raise ValueError("No readable text")
    db.add_all(rows)
    db.flush()
    s.count = len(rows)
    s.vector_store = None
    s.indexed_model = None
    s.status = "Extracted"


def run_once(business_id=None):
    with Session() as db:
        states = ["Queued", "Extracted"]
        if configured():
            states.append(PENDING)
        query = (
            select(Source)
            .join(Business)
            .where(
                Source.status.in_(states),
                Business.deleted_at.is_(None),
                Business.suspended_at.is_(None),
                or_(Source.retry_at.is_(None), Source.retry_at <= now()),
            )
        )
        if business_id:
            query = query.where(Source.business_id == business_id)
        s = db.scalar(
            query.order_by(Source.updated_at, Source.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if not s:
            return False
        if s.status == "Extracted":
            s.status = PENDING
        elif s.status == PENDING and not s.vector_store:
            # Persist the destination before any external write, even if the process dies mid-batch.
            s.vector_store = vectors.store_key()
        else:
            try:
                with accounting() as calls, db.begin_nested():
                    process(db, s)
                s.failure = s.retry_at = None
                s.attempts = 0
            except Exception as exc:
                print("Processing failed", s.id, type(exc).__name__, flush=True)
                s.attempts += 1
                s.failure = (
                    "Could not store embeddings. Check Gemini and Qdrant settings."
                    if s.status == PENDING or s.vector_store
                    else "Could not extract text. Check page availability and crawl permissions."
                )
                if isinstance(exc, ServiceError):
                    s.failure = str(exc)
                if s.attempts >= 3:
                    s.status = "Failed"
                    s.retry_at = None
                else:
                    s.retry_at = now() + timedelta(seconds=2**s.attempts)
            if calls:
                db.add(
                    Usage(
                        business_id=s.business_id,
                        outcome="indexing" if not s.failure else "indexing_error",
                        calls=calls,
                    )
                )
        s.updated_at = now()
        db.commit()
        record_heartbeat(worked=True)
        return True


def record_heartbeat(worker_name: str = "knowledge-worker", worked: bool = False) -> None:
    from .admin_models import WorkerHeartbeat

    ts = now()
    with Session() as db:
        hb = db.scalar(select(WorkerHeartbeat).filter_by(worker_name=worker_name))
        if not hb:
            hb = WorkerHeartbeat(
                worker_name=worker_name,
                status="healthy",
                last_seen_at=ts,
                last_job_at=ts if worked else None,
                details={"redis_configured": bool(settings.redis_url)},
            )
            db.add(hb)
        else:
            hb.status = "healthy"
            hb.last_seen_at = ts
            if worked:
                hb.last_job_at = ts
            hb.details = {"redis_configured": bool(settings.redis_url)}
        db.commit()


def process_billing_lifecycle(reconcile: bool = False) -> dict[str, int] | int:
    from . import billing

    if reconcile:
        return billing.reconcile_subscriptions()
    return billing.process_scheduled_downgrades()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--business-id")
    parser.add_argument(
        "--drain", action="store_true", help="Process currently ready work and exit"
    )
    args = parser.parse_args()
    print("ReplyPilot worker started", flush=True)
    process_billing_lifecycle(reconcile=True)
    last_reconcile_at = now()
    record_heartbeat(worked=False)
    ticks = 0
    while True:
        try:
            worked = run_once(args.business_id)
            ticks += 1
            if not worked and ticks % 6 == 0:
                due_reconcile = (now() - last_reconcile_at) >= timedelta(hours=24)
                process_billing_lifecycle(reconcile=due_reconcile)
                if due_reconcile:
                    last_reconcile_at = now()
                record_heartbeat(worked=False)
            if args.drain and not worked:
                break
            sleep(0.25 if worked else 1.5)
        except Exception as exc:
            if args.drain:
                raise
            print("Queue unavailable", type(exc).__name__, flush=True)
            sleep(10)
