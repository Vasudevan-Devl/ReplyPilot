"""Assign an explicit plan to isolated QA workspaces without a payment gateway."""

from sqlalchemy.orm import Session
from backend.app.billing import ensure_subscription, ensure_default_plans


def set_plan(engine, bid, code="business"):
    with Session(engine) as db:
        sub, _ = ensure_subscription(db, bid)
        plan = next(p for p in ensure_default_plans(db) if p.code == code)
        sub.plan_id = plan.id
        sub.provider = "fixture" if plan.price_inr_paise else "free"
        db.commit()
