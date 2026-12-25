from .test_api import client, signup, a, b, creds
from backend.app.widget import buckets
from backend.app.config import settings
from backend.app import gemini
from sqlalchemy.orm import Session
from backend.app.widget_models import Thread
from backend.app.models import now
from datetime import timedelta
from uuid import uuid4
import pytest

site = "http://localhost:8126"
root = "/api/v1/channels/website"
public = "/api/v1/chat/"


@pytest.fixture
def widget(client):
    buckets.clear()
    signup(client)
    bid = client.post(b, json={"name": "Shop"}).json()["id"]
    params = {"business_id": bid}
    result = client.put(root, params=params, json=dict(enabled=True, origins=[site]))
    assert result.status_code == 200, result.text
    bot = result.json()["bot_id"]

    def post(path, body=None, origin=site):
        return client.post(
            public + path,
            params={"bot_id": bot},
            json=body or {},
            headers={"Origin": origin},
        )

    return client, params, bot, post


def test_origin_gate(widget):
    c, p, bot, post = widget
    assert post("config", origin="http://localhost:8127").status_code == 403
    assert post("config", origin="null").status_code == 403
    assert post("config").headers["access-control-allow-origin"] == site
    assert "access-control-allow-credentials" not in post("config").headers
    assert (
        c.options(
            public + "message",
            params={"bot_id": bot},
            headers={"origin": site, "access-control-request-method": "POST"},
        ).status_code
        == 204
    )
    assert (
        c.put(
            root, params=p, json=dict(enabled=True, origins=["https://example.org"])
        ).json()["verified"]
        == []
    )
    assert post("config", origin="https://example.org").status_code == 403
    assert post("config").status_code == 403
    assert (
        c.put(root, params=p, json=dict(origins=["http://example.org"])).status_code
        == 422
    )


def test_human(widget):
    c, p, bot, post = widget
    token = post("session").json()["token"]
    data = dict(token=token, text="Hello", request_id=str(uuid4()))
    assert post("message", data).json()["handoff"]
    assert len(post("message", data).json()["messages"]) == 1
    assert (
        post("handoff", dict(token=token, contact="a@example.org")).status_code == 200
    )
    item = c.get(root + "/conversations", params=p).json()[0]
    assert item["contact"] == "a@example.org"
    path = root + "/conversations/" + item["id"]
    assert (
        c.post(path + "/reply", params=p, json={"text": "Welcome"}).status_code == 200
    )
    assert (
        post("history", dict(token=token)).json()["messages"][-1]["text"] == "Welcome"
    )
    other = post("session").json()["token"]
    assert post("history", dict(token=other)).json()["messages"] == []
    c.post(a + "register", json={**creds, "email": "other@example.org"})
    second = c.post(b, json={"name": "Second"}).json()["id"]
    assert c.get(path, params={"business_id": second}).status_code == 404
    assert c.get(root, params=p).status_code == 404
    with Session(c.db) as db:
        db.get(Thread, item["id"]).expires = now() - timedelta(seconds=1)
        db.commit()
    assert post("history", dict(token=token)).status_code == 401


def test_widget_ai(widget):
    c, p, bot, post = widget
    c.put(
        "/api/v1/ai/assistant",
        params=p,
        json={"enabled": True, "instructions": "internal rules"},
    )
    token = post("session").json()["token"]
    data = dict(token=token, text="விலை என்ன?", request_id=str(uuid4()))
    response = post("message", data)
    assert "internal rules" not in response.text and "retrieval" not in response.text
    m = response.json()["messages"][-1]
    assert m["sender"] == "assistant" and "தகவல்" in m["text"]
    f = dict(message_id=m["id"], token=token, helpful=True)
    assert post("feedback", f).json()["messages"][-1]["helpful"]
    assert (
        post("feedback", {**f, "token": post("session").json()["token"]}).status_code
        == 404
    )
    post("handoff", dict(token=token))
    assert (
        post("message", {**data, "request_id": str(uuid4())}).json()["messages"][-1][
            "sender"
        ]
        == "visitor"
    )
    for _ in range(12):
        r = post("message", data)
    assert r.status_code == 429


def test_prechat_lead_capture(widget):
    c, p, bot, post = widget
    cfg = post("config").json()
    assert cfg["prechat"] is True

    sess = post("session").json()
    token = sess["token"]
    assert sess["lead_captured"] is False

    # Invalid phone rejected
    assert (
        post("lead", dict(token=token, name="Karthik", phone="123")).status_code == 422
    )

    # Valid pre-chat name + phone saves Contact, Lead, and unlocks lead_captured
    res = post("lead", dict(token=token, name="Karthik", phone="+91 98765 43210"))
    assert res.status_code == 200
    assert res.json()["lead_captured"] is True

    leads = c.get("/api/v1/leads", params=p).json()["items"]
    assert len(leads) == 1
    assert leads[0]["name"] == "Karthik"
    assert leads[0]["phone"] == "+91 98765 43210"
    assert leads[0]["source"] == "prechat"

    contacts = c.get("/api/v1/contacts", params=p).json()
    assert len(contacts) == 1 and contacts[0]["name"] == "Karthik"

    # Follow-up question keeps the same lead without duplicating
    c.put("/api/v1/ai/assistant", params=p, json={"enabled": True})
    msg = post("message", dict(token=token, text="What is the price?", request_id=str(uuid4())))
    assert msg.status_code == 200 and msg.json()["lead_captured"] is True
    assert len(c.get("/api/v1/leads", params=p).json()["items"]) == 1


def test_widget_branding_themes_and_suggestions_isolation(widget):
    c, p, bot, post = widget
    from backend.app.crm_models import FAQ

    # With AI enabled and an FAQ, auto-derived suggested questions come from FAQ
    c.put("/api/v1/ai/assistant", params=p, json={"enabled": True, "name": "Nova AI"})
    with Session(c.db) as db:
        db.add(FAQ(business_id=p["business_id"], question="What is your warranty?", answer="2 years."))
        db.commit()
    cfg = post("config").json()
    assert cfg["appearance"] == "light"
    assert cfg["show_welcome_bubble"] is True
    assert cfg["suggested_questions"] == ["What is your warranty?"]

    # Custom dark appearance, proactive bubble text, and custom suggestions
    up = c.put(
        root,
        params=p,
        json=dict(
            enabled=True,
            origins=[site],
            title="Nova Concierge",
            color="#7c3aed",
            position="left",
            appearance="dark",
            show_welcome_bubble=True,
            welcome_bubble_text="Hi! Ask Nova Concierge anything.",
            suggested_questions=["Check order status", "View pricing"],
        ),
    )
    assert up.status_code == 200
    cfg2 = post("config").json()
    assert cfg2["appearance"] == "dark"
    assert cfg2["position"] == "left"
    assert cfg2["welcome_bubble_text"] == "Hi! Ask Nova Concierge anything."
    assert cfg2["suggested_questions"] == ["Check order status", "View pricing"]

    # Second business keeps its own independent default light config
    c.post(a + "register", json={**creds, "email": "brand2@example.org"})
    b2 = c.post(b, json={"name": "Second Brand"}).json()["id"]
    w2 = c.put(
        root,
        params={"business_id": b2},
        json=dict(enabled=True, origins=[site], title="Brand2 Bot"),
    ).json()["bot_id"]
    cfg_b2 = c.post(public + "config", params={"bot_id": w2}, json={}, headers={"Origin": site}).json()
    assert cfg_b2["title"] == "Brand2 Bot" and cfg_b2["appearance"] == "light" and cfg_b2["position"] == "right"
