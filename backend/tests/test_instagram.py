from .plans import set_plan
import hashlib
import hmac
import json
from datetime import timedelta
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session
from .test_api import a, b, client, creds, signup
from backend.app import rag
from backend.app.ai_models import Usage
from backend.app.channel_models import ChannelCredential
from backend.app.integrations import instagram, whatsapp
from backend.app.models import Member, now
from backend.app.widget_models import Thread


def _sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _setup_business(c):
    signup(c)
    bid = c.post(b, json={"name": "Instagram Studio"}).json()["id"]
    set_plan(c.db, bid)
    return bid, {"business_id": bid}


def test_instagram_connect_security_and_personal_rejection(client, monkeypatch):
    bid, p = _setup_business(client)
    res = client.get("/api/v1/channels", params=p)
    assert res.status_code == 200
    assert res.json()["instagram"]["status"] == "unconfigured"
    assert client.get("/api/v1/channels/instagram/oauth-url", params=p).status_code == 409

    def reject_personal(ig_id, token):
        raise whatsapp.MetaAPIError(
            "Personal Instagram accounts are not supported.", 422
        )

    monkeypatch.setattr(instagram, "verify_account", reject_personal)
    bad = client.post(
        "/api/v1/channels/instagram/connect",
        params=p,
        json={"ig_account_id": "ig-personal", "access_token": "tok"},
    )
    assert bad.status_code == 422
    assert client.get("/api/v1/channels", params=p).json()["instagram"]["status"] == "unconfigured"

    monkeypatch.setattr(
        instagram,
        "verify_account",
        lambda ig_id, tok: {"id": ig_id, "username": "indigoshop", "name": "Indigo Shop"},
    )
    ok = client.post(
        "/api/v1/channels/instagram/connect",
        params=p,
        json={
            "ig_account_id": "ig-1001",
            "page_id": "page-1001",
            "access_token": "ig-secret-token-value",
            "verify_token": "ig-verify-123",
            "app_secret": "ig-app-secret",
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["status"] == "connected"
    assert body["display_identifier"] == "@indigoshop"
    assert "ig-secret-token-value" not in json.dumps(body)

    # Cross-tenant collision & isolation
    other = {**creds, "email": "other-ig@example.org"}
    other_uid = client.post(a + "register", json=other).json()["id"]
    other_bid = client.post(b, json={"name": "Second Studio"}).json()["id"]
    set_plan(client.db, other_bid)
    assert client.get("/api/v1/channels", params=p).status_code == 404
    assert (
        client.post(
            "/api/v1/channels/instagram/connect",
            params={"business_id": other_bid},
            json={"ig_account_id": "ig-1001", "access_token": "tok"},
        ).status_code
        == 409
    )

    with Session(client.db) as db:
        db.add(Member(business_id=bid, user_id=other_uid, role="agent"))
        db.commit()
    assert client.post("/api/v1/channels/instagram/disconnect", params=p).status_code == 403

    client.post(a + "login", json=creds)
    assert client.post("/api/v1/channels/instagram/disconnect", params=p).status_code == 200
    with Session(client.db) as db:
        assert db.scalar(select(ChannelCredential).filter_by(business_id=bid)) is None


def test_instagram_webhook_dm_echo_read_and_takeover(client, monkeypatch):
    bid, p = _setup_business(client)
    monkeypatch.setattr(
        instagram,
        "verify_account",
        lambda ig_id, tok: {"id": ig_id, "username": "indigodm", "name": "Indigo DM"},
    )
    app_secret = "ig-webhook-secret"
    assert (
        client.post(
            "/api/v1/channels/instagram/connect",
            params=p,
            json={
                "ig_account_id": "ig-777",
                "page_id": "page-777",
                "access_token": "ig-tok-777",
                "verify_token": "ig-vtok",
                "app_secret": app_secret,
                "enabled": True,
            },
        ).status_code
        == 200
    )
    assert client.put("/api/v1/ai/assistant", params=p, json={"enabled": True}).status_code == 200

    assert (
        client.get(
            "/webhooks/instagram",
            params={"hub.mode": "subscribe", "hub.verify_token": "bad", "hub.challenge": "1"},
        ).status_code
        == 403
    )
    ok_v = client.get(
        "/webhooks/instagram",
        params={"hub.mode": "subscribe", "hub.verify_token": "ig-vtok", "hub.challenge": "chal"},
    )
    assert ok_v.status_code == 200 and ok_v.text == "chal"

    sent = []

    def fake_send_dm(target, token, recipient_id, text):
        sent.append((target, recipient_id, text))
        return "mid.out." + str(len(sent))

    monkeypatch.setattr(instagram, "send_dm", fake_send_dm)
    monkeypatch.setattr(
        rag,
        "answer",
        lambda *args: {
            "outcome": "answered",
            "answer": "Warranty is 18 months.",
            "references": [{"chunk_id": "c1"}],
            "retrieval": [],
        },
    )

    dm_payload = {
        "object": "instagram",
        "entry": [
            {
                "id": "ig-777",
                "time": 1700000000,
                "messaging": [
                    {
                        "sender": {"id": "ig-user-55"},
                        "recipient": {"id": "ig-777"},
                        "timestamp": 1700000001,
                        "message": {"mid": "mid.in.1", "text": "Warranty period?"},
                    },
                    {
                        "sender": {"id": "ig-777"},
                        "recipient": {"id": "ig-user-55"},
                        "timestamp": 1700000002,
                        "message": {"mid": "mid.echo.1", "text": "echo", "is_echo": True},
                    },
                ],
            }
        ],
    }
    raw = json.dumps(dm_payload).encode()

    assert (
        client.post(
            "/webhooks/instagram",
            content=raw,
            headers={"content-type": "application/json", "x-hub-signature-256": "sha256=bad"},
        ).status_code
        == 403
    )

    r1 = client.post(
        "/webhooks/instagram",
        content=raw,
        headers={"content-type": "application/json", "x-hub-signature-256": _sign(raw, app_secret)},
    )
    assert r1.status_code == 200
    assert len(sent) == 1 and sent[0][1] == "ig-user-55"

    # Duplicate delivery ignored
    r_dup = client.post(
        "/webhooks/instagram",
        content=raw,
        headers={"content-type": "application/json", "x-hub-signature-256": _sign(raw, app_secret)},
    )
    assert r_dup.status_code == 200 and len(sent) == 1

    inbox_list = client.get("/api/v1/conversations", params=p | {"channel": "instagram"}).json()
    assert len(inbox_list["items"]) == 1
    tid = inbox_list["items"][0]["id"]

    # Read watermark updates sent message status to read
    read_payload = {
        "object": "instagram",
        "entry": [
            {
                "id": "ig-777",
                "messaging": [
                    {
                        "sender": {"id": "ig-user-55"},
                        "recipient": {"id": "ig-777"},
                        "read": {"watermark": 1700000010},
                    }
                ],
            }
        ],
    }
    rraw = json.dumps(read_payload).encode()
    assert (
        client.post(
            "/webhooks/instagram",
            content=rraw,
            headers={"content-type": "application/json", "x-hub-signature-256": _sign(rraw, app_secret)},
        ).status_code
        == 200
    )
    msgs = client.get(f"/api/v1/conversations/{tid}/messages", params=p).json()
    assert msgs[-1]["delivery_status"] == "read"

    # Human takeover + manual reply + 24h window check
    assert client.post(f"/api/v1/conversations/{tid}/takeover", params=p).status_code == 200
    assert (
        client.post(
            f"/api/v1/conversations/{tid}/messages",
            params=p,
            json={"request_id": str(uuid4()), "text": "Hi from agent!"},
        ).status_code
        == 200
    )
    assert len(sent) == 2

    with Session(client.db) as db:
        t = db.get(Thread, tid)
        t.expires = now() - timedelta(minutes=1)
        db.commit()
    assert (
        client.post(
            f"/api/v1/conversations/{tid}/messages",
            params=p,
            json={"request_id": str(uuid4()), "text": "Expired reply"},
        ).status_code
        == 409
    )
    with Session(client.db) as db:
        u = db.scalar(select(Usage).filter_by(business_id=bid))
        assert u is not None and u.outcome == "instagram_answered"
