import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from backend.app.main import app, requests
from backend.app.database import Base, database
from backend.app.models import Member, Reset, now
from backend.app.auth import digest
from datetime import timedelta
from backend.app.config import settings


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "origin", "http://127.0.0.1:8000")
    monkeypatch.setattr(settings, "razorpay_key_id", "")
    monkeypatch.setattr(settings, "razorpay_key_secret", "")
    monkeypatch.setattr(settings, "razorpay_webhook_secret", "")
    monkeypatch.setattr(settings, "cashfree_app_id", "")
    monkeypatch.setattr(settings, "cashfree_secret_key", "")
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)

    def override():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[database] = override
    requests.clear()
    with TestClient(app, base_url=settings.origin, headers={"x-replypilot": "1"}) as c:
        c.db = engine
        yield c
    app.dependency_overrides.clear()
    engine.dispose()


creds = dict(name="Alice", email="alice@example.org", password="long-test-password")
a = "/api/v1/auth/"
b = "/api/v1/businesses"


def signup(c):
    r = c.post(a + "register", json=creds)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_sessions(client):
    c = client
    signup(c)
    assert c.post(a + "register", json=creds).status_code == 409
    old = c.cookies["refresh"]
    assert c.post(a + "refresh").status_code == 200
    assert old != c.cookies["refresh"]
    access = c.cookies["access"]
    c.post(a + "logout")
    assert c.get(a + "me", headers={"cookie": "access=" + access}).status_code == 401
    assert c.post(a + "login", json={**creds, "password": "bad"}).status_code == 401
    assert c.post(a + "login", json=creds).status_code == 200


def test_reset(client):
    c = client
    uid = signup(c)
    with Session(c.db) as db:
        db.add(
            Reset(
                user_id=uid, digest=digest("code"), expires=now() + timedelta(minutes=1)
            )
        )
        db.commit()
    data = dict(token="code", password="replacement-pass")
    assert c.post(a + "reset-password", json=data).status_code == 200
    assert c.get(a + "me").status_code == 401
    assert c.post(a + "reset-password", json=data).status_code == 400
    assert (
        c.post(a + "login", json={**creds, "password": data["password"]}).status_code
        == 200
    )


def test_tenants(client):
    c = client
    signup(c)
    path = b + "/" + c.post(b, json={"name": "Studio"}).json()["id"]
    assert c.put(path, json={"name": "Renamed"}).json()["name"] == "Renamed"
    assert c.get(path + "/members").json()[0]["role"] == "owner"
    c.post(a + "register", json={**creds, "email": "bob@example.org"})
    assert c.get(b).json() == []
    assert (
        c.get(path).status_code
        == c.delete(path).status_code
        == c.get(path + "/members").status_code
        == 404
    )
    assert c.put(path, json={"name": "Bad"}).status_code == 404


def test_roles(client):
    c = client
    signup(c)
    path = b + "/" + c.post(b, json={"name": "Studio"}).json()["id"]
    with Session(c.db) as db:
        m = db.scalar(select(Member))
        m.role = "agent"
        db.commit()
    assert (
        c.put(path, json={"name": "Denied"}).status_code
        == c.delete(path).status_code
        == 403
    )


def test_csrf(client):
    assert (
        client.post(
            a + "register", json=creds, headers={"origin": "https://other.example"}
        ).status_code
        == 403
    )
    client.headers.clear()
    assert client.post(a + "register", json=creds).status_code == 403


def test_registration_otp(client, monkeypatch):
    from backend.app import auth as auth_mod

    monkeypatch.setattr(settings, "smtp_host", "")
    signup(client)
    assert client.post(a + "send-otp").status_code == 503

    sent = []

    def fake_smtp(to_email, subject, body):
        sent.append((to_email, subject, body))

    monkeypatch.setattr(auth_mod, "_send_smtp", fake_smtp)
    monkeypatch.setattr(settings, "smtp_host", "smtp.gmail.com")
    monkeypatch.setattr(settings, "smtp_from", "sender@example.org")

    r = client.post(a + "send-otp")
    assert r.status_code == 200 and len(sent) == 1
    otp = sent[0][2].splitlines()[0].rsplit(":", 1)[-1].strip()
    assert len(otp) == 6

    # Wrong OTP fails
    assert client.post(a + "verify-otp", json={"otp": "000000"}).status_code == 400
    # Correct 6-digit OTP verifies account and is single-use
    ok = client.post(a + "verify-otp", json={"otp": otp})
    assert ok.status_code == 200 and ok.json()["verified"] is True
    assert client.post(a + "verify-otp", json={"otp": otp}).status_code == 400


def test_brevo_https_email_configured_and_send(client, monkeypatch):
    import httpx
    from backend.app import auth as auth_mod

    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "brevo_api_key", "xkeysib-test-key")
    monkeypatch.setattr(settings, "smtp_from", "replypilotvasuadmin@gmail.com")
    signup(client)
    me = client.get(a + "me")
    assert me.status_code == 200 and me.json()["email_configured"] is True

    called = []

    class Resp:
        status_code = 201

    monkeypatch.setattr(
        httpx,
        "post",
        lambda url, **kw: called.append((url, kw)) or Resp(),
    )
    auth_mod._send_smtp("user@example.org", "Hello", "Code: 123456")
    assert len(called) == 1
    assert called[0][0] == "https://api.brevo.com/v3/smtp/email"
    assert called[0][1]["headers"]["api-key"] == "xkeysib-test-key"
    assert called[0][1]["json"]["sender"]["email"] == "replypilotvasuadmin@gmail.com"
