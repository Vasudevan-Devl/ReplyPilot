"""Database-driven analytics for conversations, channels, AI usage, and leads."""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from .ai_models import Usage
from .auth import dbdep
from .billing import require_feature
from .businesses import tenant
from .crm_models import Lead, UnansweredQuestion
from .models import now
from .widget_models import Message, Thread

router = APIRouter(prefix="/analytics")


def _window(
    range_key: str, start_date: date | None, end_date: date | None
) -> tuple[datetime, datetime, date, date]:
    today = now().date()
    if range_key == "today":
        s_day, e_day = today, today
    elif range_key == "7d":
        s_day, e_day = today - timedelta(days=6), today
    elif range_key == "custom" and start_date and end_date:
        if start_date > end_date or (end_date - start_date).days > 366:
            raise HTTPException(422, "Choose a valid date range up to 366 days.")
        s_day, e_day = start_date, end_date
    else:
        s_day, e_day = today - timedelta(days=29), today
    start_dt = datetime.combine(s_day, datetime.min.time())
    end_dt = datetime.combine(e_day + timedelta(days=1), datetime.min.time())
    return start_dt, end_dt, s_day, e_day


@router.get("/overview")
def overview(
    ctx=Depends(tenant),
    db=dbdep,
    range_key: str = Query("30d", alias="range"),
    start_date: date | None = None,
    end_date: date | None = None,
):
    b, _ = ctx
    if range_key == "custom":
        require_feature(db, b.id, "advanced_analytics")
    start_dt, end_dt, s_day, e_day = _window(range_key, start_date, end_date)
    threads = db.scalars(
        select(Thread).where(
            Thread.business_id == b.id,
            Thread.created_at >= start_dt,
            Thread.created_at < end_dt,
        )
    ).all()
    msgs = db.scalars(
        select(Message).where(
            Message.business_id == b.id,
            Message.created_at >= start_dt,
            Message.created_at < end_dt,
        )
    ).all()
    leads = db.scalars(
        select(Lead).where(
            Lead.business_id == b.id,
            Lead.created_at >= start_dt,
            Lead.created_at < end_dt,
        )
    ).all()
    unanswered = db.scalars(
        select(UnansweredQuestion).where(
            UnansweredQuestion.business_id == b.id,
            UnansweredQuestion.created_at >= start_dt,
            UnansweredQuestion.created_at < end_dt,
        )
    ).all()

    # Average first-response latency (seconds) within each conversation in range
    by_conv = defaultdict(list)
    for m in msgs:
        by_conv[m.conversation_id].append(m)
    latencies = []
    for conv_msgs in by_conv.values():
        conv_msgs.sort(key=lambda x: x.position)
        last_visitor = None
        for m in conv_msgs:
            if m.sender == "visitor":
                if last_visitor is None:
                    last_visitor = m.created_at
            elif m.sender in ("assistant", "agent") and last_visitor is not None:
                diff = (m.created_at - last_visitor).total_seconds()
                if diff >= 0:
                    latencies.append(diff)
                last_visitor = None

    daily_map = {}
    cur = s_day
    while cur <= e_day:
        key = cur.isoformat()
        daily_map[key] = {
            "day": key,
            "conversations": 0,
            "messages": 0,
            "ai_responses": 0,
            "human_responses": 0,
        }
        cur += timedelta(days=1)

    for t in threads:
        k = t.created_at.date().isoformat()
        if k in daily_map:
            daily_map[k]["conversations"] += 1
    for m in msgs:
        k = m.created_at.date().isoformat()
        if k in daily_map:
            daily_map[k]["messages"] += 1
            if m.sender == "assistant":
                daily_map[k]["ai_responses"] += 1
            elif m.sender == "agent":
                daily_map[k]["human_responses"] += 1

    ai_count = sum(1 for m in msgs if m.sender == "assistant")
    human_count = sum(1 for m in msgs if m.sender == "agent")
    return {
        "range": {"start": s_day.isoformat(), "end": e_day.isoformat()},
        "total_conversations": len(threads),
        "active_conversations": sum(1 for t in threads if not t.closed),
        "closed_conversations": sum(1 for t in threads if t.closed),
        "total_messages": len(msgs),
        "ai_responses": ai_count,
        "human_responses": human_count,
        "visitor_messages": sum(1 for m in msgs if m.sender == "visitor"),
        "total_leads": len(leads),
        "converted_leads": sum(1 for l in leads if l.status == "converted"),
        "unanswered_questions": len(unanswered),
        "open_unanswered": sum(1 for u in unanswered if u.status == "open"),
        "avg_response_seconds": round(sum(latencies) / len(latencies), 1)
        if latencies
        else None,
        "daily": list(daily_map.values()),
    }


@router.get("/channels")
def channel_stats(
    ctx=Depends(tenant),
    db=dbdep,
    range_key: str = Query("30d", alias="range"),
    start_date: date | None = None,
    end_date: date | None = None,
):
    b, _ = ctx
    if range_key == "custom":
        require_feature(db, b.id, "advanced_analytics")
    start_dt, end_dt, _, _ = _window(range_key, start_date, end_date)
    threads = db.scalars(
        select(Thread).where(
            Thread.business_id == b.id,
            Thread.created_at >= start_dt,
            Thread.created_at < end_dt,
        )
    ).all()
    by_channel = Counter(t.channel for t in threads)
    by_status = Counter(
        "closed" if t.closed else "human" if t.handoff else "ai" for t in threads
    )
    return {
        "channels": {
            "website": by_channel.get("website", 0),
            "whatsapp": by_channel.get("whatsapp", 0),
            "instagram": by_channel.get("instagram", 0),
        },
        "statuses": {
            "ai": by_status.get("ai", 0),
            "human": by_status.get("human", 0),
            "closed": by_status.get("closed", 0),
        },
    }


@router.get("/usage")
def usage_stats(
    ctx=Depends(tenant),
    db=dbdep,
    range_key: str = Query("30d", alias="range"),
    start_date: date | None = None,
    end_date: date | None = None,
):
    b, _ = ctx
    if range_key == "custom":
        require_feature(db, b.id, "advanced_analytics")
    start_dt, end_dt, _, _ = _window(range_key, start_date, end_date)
    logs = db.scalars(
        select(Usage).where(
            Usage.business_id == b.id,
            Usage.created_at >= start_dt,
            Usage.created_at < end_dt,
        )
    ).all()
    total_tokens = 0
    input_tokens = 0
    output_tokens = 0
    estimated_usd = 0.0
    cost_known = False
    outcomes = Counter()
    for log in logs:
        outcomes[log.outcome] += 1
        for c in log.calls or []:
            if c.get("input_tokens"):
                input_tokens += int(c["input_tokens"])
            if c.get("output_tokens"):
                output_tokens += int(c["output_tokens"])
            if c.get("total_tokens"):
                total_tokens += int(c["total_tokens"])
            if c.get("estimated_usd") is not None:
                estimated_usd += float(c["estimated_usd"])
                cost_known = True

    visitor_msgs = db.scalars(
        select(Message.content).where(
            Message.business_id == b.id,
            Message.sender == "visitor",
            Message.created_at >= start_dt,
            Message.created_at < end_dt,
        )
    ).all()
    q_counts = Counter(m.strip() for m in visitor_msgs if m and len(m.strip()) <= 200)
    popular = [{"question": q, "count": cnt} for q, cnt in q_counts.most_common(10)]
    return {
        "ai_runs": len(logs),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "estimated_usd": round(estimated_usd, 6) if cost_known else None,
        "outcomes": dict(outcomes),
        "popular_questions": popular,
    }


@router.get("/leads")
def lead_stats(
    ctx=Depends(tenant),
    db=dbdep,
    range_key: str = Query("30d", alias="range"),
    start_date: date | None = None,
    end_date: date | None = None,
):
    b, _ = ctx
    if range_key == "custom":
        require_feature(db, b.id, "advanced_analytics")
    start_dt, end_dt, _, _ = _window(range_key, start_date, end_date)
    leads = db.scalars(
        select(Lead).where(
            Lead.business_id == b.id,
            Lead.created_at >= start_dt,
            Lead.created_at < end_dt,
        )
    ).all()
    by_status = Counter(l.status for l in leads)
    by_channel = Counter(l.channel for l in leads)
    total = len(leads)
    converted = by_status.get("converted", 0)
    return {
        "total": total,
        "conversion_rate": round((converted / total) * 100, 1) if total else 0.0,
        "statuses": {
            s: by_status.get(s, 0)
            for s in ("new", "contacted", "qualified", "converted", "lost")
        },
        "channels": dict(by_channel),
    }
