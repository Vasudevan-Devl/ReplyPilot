"""Opt-in test against the migrated schema. All data uses one rollback-only transaction."""

import os, uuid, pytest
from sqlalchemy.orm import Session
from backend.app.database import database, engine
from backend.app.main import app
from .test_api import TestClient, settings, b, a, creds


@pytest.mark.skipif(os.getenv("TEST_MYSQL") != "1", reason="opt-in database test")
def test_migrated_schema():
    with engine.connect() as conn:
        tx = conn.begin()

        def override():
            with Session(
                conn, expire_on_commit=False, join_transaction_mode="rollback_only"
            ) as db:
                yield db

        app.dependency_overrides[database] = override
        try:
            with TestClient(
                app, base_url=settings.origin, headers={"x-replypilot": "1"}
            ) as c:
                assert c.get("/api/v1/health").status_code == 200
                assert c.get("/openapi.json").status_code == 200
                data = {**creds, "email": uuid.uuid4().hex + "@example.org"}
                assert c.post(a + "register", json=data).status_code == 201
                path = b + "/" + c.post(b, json={"name": "தமிழ்"}).json()["id"]
                assert c.get(path).json()["name"] == "தமிழ்"
                c.post(a + "logout")
                assert c.post(a + "login", json=data).status_code == 200
                assert c.delete(path).status_code == 200
                assert c.get(path).status_code == 404
        finally:
            tx.rollback()
            app.dependency_overrides.clear()


@pytest.mark.skipif(os.getenv("TEST_MYSQL") != "1", reason="opt-in database test")
def test_two_widget_chats_one_reply_remaining(monkeypatch):
    """Race two isolated visitor requests with a barrier in place of external generation."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from sqlalchemy import delete
    from backend.app import widget, billing
    from backend.app.models import Business
    from backend.app.ai_models import Assistant
    from backend.app.widget_models import Widget

    bid = str(uuid.uuid4())
    origin = "https://qa.example.org"
    barrier = Barrier(2)

    def synchronized_result(*args):
        barrier.wait(timeout=10)
        return dict(retrieval=[], outcome="unanswered", answer="Test fallback")

    monkeypatch.setattr(widget.rag, "answer", synchronized_result)
    with Session(engine, expire_on_commit=False) as db:
        db.add(Business(id=bid, name="Concurrent quota QA"))
        db.flush()
        bot = Widget(business_id=bid, config={"enabled": True}, verified=[origin])
        db.add_all([bot, Assistant(business_id=bid, config={"enabled": True})])
        _, plan = billing.ensure_subscription(db, bid)
        limit = plan.monthly_ai_replies
        billing.get_usage(db, bid).ai_replies = limit - 1
        db.commit()

    def chat(token):
        with Session(engine, expire_on_commit=False) as db:
            data = widget.Send(
                token=token, request_id=uuid.uuid4(), text="Test question"
            )
            return widget.message(data, (bot, origin), db)

    try:
        with Session(engine, expire_on_commit=False) as db:
            tokens = [widget.open_chat((bot, origin), db)["token"] for _ in range(2)]
        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(chat, tokens))
        assert sorted(len(r["messages"]) for r in replies) == [1, 2]
        assert sum(r["handoff"] for r in replies) == 1
        with Session(engine) as db:
            usage = billing.get_usage(db, bid)
            assert usage.ai_replies == limit and usage.messages_sent == 1
    finally:
        with Session(engine) as db:
            db.execute(delete(Business).filter_by(id=bid))
            db.commit()
