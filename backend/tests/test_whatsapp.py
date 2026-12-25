from .plans import set_plan
import hashlib
import hmac
import json
from datetime import timedelta
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session
from .test_api import a, b, client, creds, signup
from backend.app import channels as channels_mod
from backend.app import rag
from backend.app.ai_models import Usage
from backend.app.channel_models import Channel, ChannelCredential, WebhookEvent
from backend.app.config import settings
from backend.app.integrations import whatsapp
from backend.app.models import Member, now
from backend.app.widget_models import Message, Thread


def _sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _setup_business(c):
    signup(c)
    bid = c.post(b, json={"name": "WhatsApp Shop"}).json()["id"]
    set_plan(c.db, bid)
    return bid, {"business_id": bid}


def test_whatsapp_unconfigured_and_connect_security(client, monkeypatch):
    bid, p = _setup_business(client)
    res = client.get("/api/v1/channels", params=p)
    assert res.status_code == 200
    assert res.json()["whatsapp"]["status"] == "unconfigured"
    assert res.json()["whatsapp"]["server_configured"] is False
    assert client.get("/api/v1/channels/whatsapp/oauth-url", params=p).status_code == 409

    def fail_verify(phone_id, token):
        raise whatsapp.MetaAPIError("Meta rejected the WhatsApp access token.", 401)

    monkeypatch.setattr(whatsapp, "verify_phone_number", fail_verify)
    bad = client.post(
        "/api/v1/channels/whatsapp/connect",
        params=p,
        json={
            "waba_id": "waba-1",
            "phone_number_id": "pn-1",
            "access_token": "bad-token",
        },
    )
    assert bad.status_code == 401
    assert client.get("/api/v1/channels", params=p).json()["whatsapp"]["status"] == "unconfigured"

    monkeypatch.setattr(
        whatsapp,
        "verify_phone_number",
        lambda pid, tok: {
            "id": pid,
            "display_phone_number": "+91 98765 43210",
            "verified_name": "Indigo Store",
            "quality_rating": "GREEN",
        },
    )
    secret_token = "EAAG-live-secret-token-value"
    ok = client.post(
        "/api/v1/channels/whatsapp/connect",
        params=p,
        json={
            "waba_id": "waba-1",
            "phone_number_id": "pn-100",
            "access_token": secret_token,
            "verify_token": "verify-me-123",
            "app_secret": "app-sec-xyz",
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "connected"
    assert body["display_identifier"] == "+91 98765 43210"
    assert secret_token not in json.dumps(body)
    assert "app-sec-xyz" not in json.dumps(body)

    with Session(client.db) as db:
        cred = db.scalar(select(ChannelCredential).filter_by(business_id=bid))
        assert cred is not None
        assert cred.encrypted_access_token != secret_token
        assert secret_token not in cred.encrypted_access_token

    # Second tenant cannot claim the same phone_number_id or view first tenant's channels
    other_creds = {**creds, "email": "other-wa@example.org"}
    other_uid = client.post(a + "register", json=other_creds).json()["id"]
    other_bid = client.post(b, json={"name": "Other Biz"}).json()["id"]
    set_plan(client.db, other_bid)
    assert client.get("/api/v1/channels", params=p).status_code == 404
    assert (
        client.post(
            "/api/v1/channels/whatsapp/connect",
            params={"business_id": other_bid},
            json={
                "waba_id": "waba-2",
                "phone_number_id": "pn-100",
                "access_token": secret_token,
            },
        ).status_code
        == 409
    )

    # Support agent cannot connect or disconnect WhatsApp
    with Session(client.db) as db:
        db.add(Member(business_id=bid, user_id=other_uid, role="agent"))
        db.commit()
    agent_view = client.get("/api/v1/channels", params=p)
    assert agent_view.status_code == 200
    assert "webhook_url" not in agent_view.json()["whatsapp"]
    assert client.post("/api/v1/channels/whatsapp/disconnect", params=p).status_code == 403

    client.post(a + "login", json=creds)
    assert client.post("/api/v1/channels/whatsapp/disconnect", params=p).status_code == 200
    with Session(client.db) as db:
        assert db.scalar(select(ChannelCredential).filter_by(business_id=bid)) is None


def test_whatsapp_webhook_rag_dedup_statuses_and_takeover(client, monkeypatch):
    bid, p = _setup_business(client)
    monkeypatch.setattr(
        whatsapp,
        "verify_phone_number",
        lambda pid, tok: {
            "id": pid,
            "display_phone_number": "+91 90000 11111",
            "verified_name": "Indigo Support",
            "quality_rating": "GREEN",
        },
    )
    app_secret = "wa-test-secret-key"
    assert (
        client.post(
            "/api/v1/channels/whatsapp/connect",
            params=p,
            json={
                "waba_id": "waba-9",
                "phone_number_id": "pn-999",
                "access_token": "tok-abc",
                "verify_token": "vtok-999",
                "app_secret": app_secret,
                "enabled": True,
            },
        ).status_code
        == 200
    )
    assert client.put("/api/v1/ai/assistant", params=p, json={"enabled": True}).status_code == 200

    # Handshake verification
    assert (
        client.get(
            "/webhooks/whatsapp",
            params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "123"},
        ).status_code
        == 403
    )
    ok_verify = client.get(
        "/webhooks/whatsapp",
        params={"hub.mode": "subscribe", "hub.verify_token": "vtok-999", "hub.challenge": "998877"},
    )
    assert ok_verify.status_code == 200 and ok_verify.text == "998877"

    sent_calls = []

    def fake_send(phone_id, token, to, body):
        sent_calls.append((phone_id, to, body))
        return "wamid.out." + str(len(sent_calls))

    monkeypatch.setattr(whatsapp, "send_text_message", fake_send)
    monkeypatch.setattr(
        whatsapp,
        "send_template_message",
        lambda phone_id, token, to, tpl, lang="en_US", components=None: "wamid.tpl.1",
    )
    monkeypatch.setattr(
        rag,
        "answer",
        lambda *args: {
            "outcome": "answered",
            "answer": "The Indigo bag costs INR 749.",
            "references": [{"chunk_id": "c1"}],
            "retrieval": [],
        },
    )

    incoming = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba-9",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": "pn-999"},
                            "contacts": [{"wa_id": "919876543210", "profile": {"name": "Karthik"}}],
                            "messages": [
                                {
                                    "from": "919876543210",
                                    "id": "wamid.in.1",
                                    "timestamp": "1700000001",
                                    "type": "text",
                                    "text": {"body": "Price of Indigo bag?"},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }
    raw = json.dumps(incoming).encode()

    # Unsigned or tampered webhook must be rejected
    assert (
        client.post(
            "/webhooks/whatsapp",
            content=raw,
            headers={"content-type": "application/json", "x-hub-signature-256": "sha256=bad"},
        ).status_code
        == 403
    )

    # Signed valid webhook triggers AI reply
    r1 = client.post(
        "/webhooks/whatsapp",
        content=raw,
        headers={"content-type": "application/json", "x-hub-signature-256": _sign(raw, app_secret)},
    )
    assert r1.status_code == 200
    assert len(sent_calls) == 1
    assert sent_calls[0][1] == "919876543210" and "749" in sent_calls[0][2]

    # Duplicate webhook delivery is ignored cleanly
    r_dup = client.post(
        "/webhooks/whatsapp",
        content=raw,
        headers={"content-type": "application/json", "x-hub-signature-256": _sign(raw, app_secret)},
    )
    assert r_dup.status_code == 200
    assert len(sent_calls) == 1

    # Conversation appears in Unified Inbox with WhatsApp channel and contact
    inbox_list = client.get("/api/v1/conversations", params=p | {"channel": "whatsapp"}).json()
    assert len(inbox_list["items"]) == 1
    tid = inbox_list["items"][0]["id"]
    assert inbox_list["items"][0]["contact"]["name"] == "Karthik"

    # Delivery status webhook updates outgoing AI message
    status_payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba-9",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {"phone_number_id": "pn-999"},
                            "statuses": [
                                {"id": "wamid.out.1", "status": "delivered", "timestamp": "1700000002"}
                            ],
                        },
                    }
                ],
            }
        ],
    }
    sraw = json.dumps(status_payload).encode()
    assert (
        client.post(
            "/webhooks/whatsapp",
            content=sraw,
            headers={"content-type": "application/json", "x-hub-signature-256": _sign(sraw, app_secret)},
        ).status_code
        == 200
    )
    msgs = client.get(f"/api/v1/conversations/{tid}/messages", params=p).json()
    assert len(msgs) == 2
    assert msgs[-1]["delivery_status"] == "delivered"

    # Human takeover stops AI on next WhatsApp message, and manual reply sends via Cloud API
    assert client.post(f"/api/v1/conversations/{tid}/takeover", params=p).status_code == 200
    incoming2 = json.loads(raw)
    incoming2["entry"][0]["changes"][0]["value"]["messages"][0]["id"] = "wamid.in.2"
    incoming2["entry"][0]["changes"][0]["value"]["messages"][0]["text"]["body"] = "Need agent"
    raw2 = json.dumps(incoming2).encode()
    assert (
        client.post(
            "/webhooks/whatsapp",
            content=raw2,
            headers={"content-type": "application/json", "x-hub-signature-256": _sign(raw2, app_secret)},
        ).status_code
        == 200
    )
    assert len(sent_calls) == 1  # No AI auto-reply during takeover

    agent_reply = client.post(
        f"/api/v1/conversations/{tid}/messages",
        params=p,
        json={"request_id": str(uuid4()), "text": "Hello Karthik, agent here."},
    )
    assert agent_reply.status_code == 200
    assert len(sent_calls) == 2

    # Expired 24h window blocks free-form reply (409), allows approved template send
    with Session(client.db) as db:
        t = db.get(Thread, tid)
        t.expires = now() - timedelta(minutes=1)
        db.commit()
    expired_reply = client.post(
        f"/api/v1/conversations/{tid}/messages",
        params=p,
        json={"request_id": str(uuid4()), "text": "Late reply"},
    )
    assert expired_reply.status_code == 409
    assert "24-hour" in expired_reply.json()["detail"]

    tpl_reply = client.post(
        f"/api/v1/conversations/{tid}/template",
        params=p,
        json={"request_id": str(uuid4()), "template_name": "follow_up", "language_code": "en_US"},
    )
    assert tpl_reply.status_code == 200
    with Session(client.db) as db:
        u = db.scalar(select(Usage).filter_by(business_id=bid))
        assert u is not None and u.outcome == "whatsapp_answered"
