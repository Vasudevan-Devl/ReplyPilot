from datetime import date
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session
from .test_api import a, b, client, creds, signup
from .test_widget import widget
from backend.app import rag
from backend.app.knowledge_models import Source


def test_leads_pipeline_csv_and_isolation(client):
    signup(client)
    bid = client.post(b, json={"name": "CRM Shop"}).json()["id"]
    p = {"business_id": bid}

    # Manual lead creation & CSV injection sanitization
    lead = client.post(
        "/api/v1/leads",
        params=p,
        json={
            "name": "=CMD()",
            "email": "buyer@example.org",
            "phone": "+91 98765 00000",
            "interested_product": "Travel Bag",
            "budget": "INR 1000",
            "enquiry_details": "Want 5 units",
        },
    )
    assert lead.status_code == 201
    lid = lead.json()["id"]

    assert (
        client.put(
            f"/api/v1/leads/{lid}", params=p, json={"status": "qualified"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/leads/{lid}/notes",
            params=p,
            json={"text": "Sent bulk quote"},
        ).status_code
        == 200
    )
    acts = client.get(f"/api/v1/leads/{lid}/activities", params=p).json()
    assert len(acts) == 3
    assert any(x["kind"] == "status_change" for x in acts)

    csv_res = client.get("/api/v1/leads/export", params=p)
    assert csv_res.status_code == 200
    assert "'=CMD()" in csv_res.text and "buyer@example.org" in csv_res.text

    # Second business cannot access first business's leads
    client.post(a + "register", json={**creds, "email": "other-crm@example.org"})
    other_bid = client.post(b, json={"name": "Other CRM"}).json()["id"]
    assert client.get("/api/v1/leads", params=p).status_code == 404
    assert client.get("/api/v1/leads", params={"business_id": other_bid}).json()["items"] == []
    assert client.put(f"/api/v1/leads/{lid}", params={"business_id": other_bid}, json={"status": "lost"}).status_code == 404


def test_widget_lead_capture_unanswered_faq_analytics_notifications(widget, monkeypatch):
    c, p, bot, post = widget
    c.put("/api/v1/ai/assistant", params=p, json={"enabled": True})
    token = post("session").json()["token"]

    # Unknown question records unanswered question + notification + captures voluntary lead details
    monkeypatch.setattr(
        rag,
        "answer",
        lambda *args: {
            "outcome": "unanswered",
            "answer": "I don't have enough information to answer that.",
            "references": [],
            "retrieval": [],
        },
    )
    r = post(
        "message",
        dict(
            token=token,
            request_id=str(uuid4()),
            text="Do you ship to Chennai? My email is meera@example.org and budget is INR 2500",
        ),
    )
    assert r.status_code == 200

    # Auto-captured lead must have exact voluntary details only
    leads = c.get("/api/v1/leads", params=p).json()["items"]
    assert len(leads) == 1
    assert leads[0]["email"] == "meera@example.org"
    assert "2500" in leads[0]["budget"]

    # Unanswered question recorded and resolvable into FAQ + Queued Source
    uq = c.get("/api/v1/unanswered", params=p).json()["items"]
    assert len(uq) == 1
    qid = uq[0]["id"]
    resolved = c.post(
        f"/api/v1/unanswered/{qid}/resolve",
        params=p,
        json={"answer": "Yes, we ship across Chennai within 48 hours."},
    )
    assert resolved.status_code == 200
    sid = resolved.json()["source_id"]
    with Session(c.db) as db:
        src = db.get(Source, sid)
        assert src is not None and src.status == "Queued" and "48 hours" in src.content
    assert c.get("/api/v1/unanswered", params=p | {"status": "open"}).json()["items"] == []
    assert len(c.get("/api/v1/faqs", params=p).json()) == 1

    # Notifications recorded and preferences respected
    notifs = c.get("/api/v1/notifications", params=p).json()
    assert notifs["unread"] >= 3  # new_conversation, new_lead, unanswered_question
    assert c.post("/api/v1/notifications/read", params=p, json={"notification_id": None}).status_code == 200
    assert c.get("/api/v1/notifications", params=p).json()["unread"] == 0

    assert (
        c.put(
            "/api/v1/notifications/preferences",
            params=p,
            json={
                "new_conversation": False,
                "new_lead": True,
                "unanswered_question": False,
                "handoff_requested": True,
                "failed_message": True,
                "channel_disconnected": True,
                "knowledge_completed": True,
                "subscription_expiry": True,
                "usage_limit": True,
                "email_alerts": False,
            },
        ).status_code
        == 200
    )
    filtered_notifs = c.get("/api/v1/notifications", params=p).json()["items"]
    assert all(n["kind"] == "new_lead" for n in filtered_notifs)

    # Real DB-driven analytics
    ov = c.get("/api/v1/analytics/overview", params=p | {"range": "today"}).json()
    assert ov["total_conversations"] == 1
    assert ov["total_messages"] == 2
    assert ov["ai_responses"] == 1
    assert ov["total_leads"] == 1
    assert ov["unanswered_questions"] == 1
    assert ov["avg_response_seconds"] is not None

    ch = c.get("/api/v1/analytics/channels", params=p).json()
    assert ch["channels"]["website"] == 1

    us = c.get("/api/v1/analytics/usage", params=p).json()
    assert us["ai_runs"] == 1 and len(us["popular_questions"]) == 1

    ld = c.get("/api/v1/analytics/leads", params=p).json()
    assert ld["total"] == 1 and ld["statuses"]["new"] == 1
