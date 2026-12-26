"""Regression coverage for billing, isolation, worker eligibility and deployments."""

from datetime import timedelta
from pathlib import Path
import base64
import hashlib
import hmac
import json

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.app import billing, worker
from backend.app.admin_models import Enquiry
from backend.app.billing_models import PaymentTransaction
from backend.app.config import settings, container_qdrant_url
from backend.app.integrations import payments
from backend.app.models import Business, User, now
from backend.app.widget_models import Thread
from .plans import set_plan
from .test_api import client, b
from .test_widget import widget, root, site


def test_failed_renewal_deadline(widget, monkeypatch):
    c, params, *_ = widget
    bid = params["business_id"]
    set_plan(c.db, bid)
    with Session(c.db) as db:
        sub, plan = billing.ensure_subscription(db, bid)
        end = sub.current_period_end
        tx = PaymentTransaction(
            business_id=bid,
            subscription_id=sub.id,
            provider="razorpay",
            plan_id=plan.id,
            order_id="test",
            amount_paise=plan.price_inr_paise,
        )
        db.add(tx)
        billing._fail_transaction(db, tx, "pay_fail", {})
        assert sub.status == "past_due"
        db.commit()
        for day, status, allowed in [
            (1, "grace", True),
            (3, "expired", False),
            (10, "expired", False),
        ]:
            monkeypatch.setattr(billing, "now", lambda: end + timedelta(days=day))
            assert billing.check_ai_quota(db, bid)[0] is allowed
            assert sub.status == status
            db.commit()


def test_checkout_requires_capture(widget, monkeypatch):
    c, params, *_ = widget
    monkeypatch.setattr(settings, "razorpay_key_secret", "test_key")
    monkeypatch.setattr(
        payments,
        "create_order",
        lambda **kw: dict(
            provider="razorpay",
            order_id="order_123",
            amount_paise=kw["amount_paise"],
            currency="INR",
        ),
    )
    path = "/api/v1/billing/"
    assert c.post(
        path + "checkout",
        params=params,
        json=dict(plan_code="growth", provider="razorpay"),
    ).is_success
    sig = hmac.new(b"test_key", b"order_123|pay_123", hashlib.sha256).hexdigest()
    args = dict(order_id="order_123", payment_id="pay_123", signature=sig)
    payment = dict(
        id="pay_123",
        order_id="order_123",
        status="captured",
        captured=True,
        amount=49900,
        currency="INR",
    )
    for bad in [
        dict(status="authorized"),
        dict(captured=False),
        dict(amount=499),
        dict(currency="USD"),
        dict(id="pay_other"),
        dict(order_id="other"),
    ]:
        monkeypatch.setattr(payments, "fetch_razorpay_payment", lambda _: payment | bad)
        assert c.post(path + "verify", params=params, json=args).status_code in (
            409,
            422,
        )
        assert (
            c.get(path + "subscription", params=params).json()["subscription"]["plan"][
                "code"
            ]
            == "free"
        )
    monkeypatch.setattr(payments, "fetch_razorpay_payment", lambda _: payment)
    assert c.post(path + "verify", params=params, json=args).json()["status"] == "paid"


def test_cashfree_webhook_amount_and_provider(widget, monkeypatch):
    c, params, *_ = widget
    monkeypatch.setattr(settings, "cashfree_secret_key", "test_key")
    monkeypatch.setattr(settings, "razorpay_webhook_secret", "test_webhook")
    monkeypatch.setattr(
        payments,
        "create_order",
        lambda **kw: dict(
            provider="cashfree",
            order_id="ord_cf",
            amount_paise=kw["amount_paise"],
            currency="INR",
        ),
    )
    path = "/api/v1/billing/"
    assert c.post(
        path + "checkout",
        params=params,
        json=dict(plan_code="growth", provider="cashfree"),
    ).is_success
    body = json.dumps(
        dict(
            event="payment.failed",
            payload=dict(payment=dict(entity=dict(id="pay_x", order_id="ord_cf"))),
        )
    ).encode()
    signature = hmac.new(b"test_webhook", body, hashlib.sha256).hexdigest()
    assert (
        c.post(
            path + "webhook", content=body, headers={"x-razorpay-signature": signature}
        ).status_code
        == 422
    )
    for amount, code in [(1, 422), (499, 200)]:
        order = dict(order_id="ord_cf", order_amount=499, order_currency="INR")
        payment = dict(
            cf_payment_id=42,
            payment_status="SUCCESS",
            payment_amount=amount,
            payment_currency="INR",
        )
        body = json.dumps(
            dict(
                type="PAYMENT_SUCCESS_WEBHOOK", data=dict(order=order, payment=payment)
            )
        ).encode()
        signature = base64.b64encode(
            hmac.new(b"test_key", b"123" + body, hashlib.sha256).digest()
        ).decode()
        assert (
            c.post(
                path + "webhook",
                content=body,
                headers={
                    "x-webhook-signature": signature,
                    "x-webhook-timestamp": "123",
                },
            ).status_code
            == code
        )
    assert (
        c.get(path + "subscription", params=params).json()["subscription"]["plan"][
            "code"
        ]
        == "growth"
    )


def test_plan_enforcement(widget):
    c, p, *_ = widget
    assert c.post(b, json={"name": "Extra"}).status_code == 403
    assert (
        c.post(
            "/api/v1/team/invite", params=p, json={"email": "new@example.org"}
        ).status_code
        == 403
    )
    for kind in ("whatsapp", "instagram"):
        assert (
            c.post(
                f"/api/v1/channels/{kind}/toggle", params=p, json={"enabled": True}
            ).status_code
            == 403
        )
    assert (
        c.put(
            root,
            params=p,
            json=dict(enabled=True, origins=[site], logo="https://example.org/logo"),
        ).status_code
        == 403
    )
    custom = p | dict(range="custom", start_date="2025-01-01", end_date="2025-01-07")
    assert c.get("/api/v1/analytics/overview", params=custom).status_code == 403
    set_plan(c.db, p["business_id"])
    assert c.get("/api/v1/analytics/overview", params=custom).is_success
    assert [c.post(b, json={"name": f"Extra {n}"}).status_code for n in range(6)] == [
        201,
        201,
        201,
        201,
        201,
        403,
    ]


@pytest.mark.parametrize("kind", ["whatsapp", "instagram"])
def test_website_route_rejects_social_threads(widget, kind):
    c, p, *_ = widget
    with Session(c.db) as db:
        t = Thread(**p, channel=kind, sequence=1, expires=now() + timedelta(hours=1))
        db.add(t)
        db.commit()
        tid = t.id
    listing = root + "/conversations"
    assert c.get(listing, params=p).json() == []
    assert c.get(listing + "/" + tid, params=p).status_code == 404
    assert (
        c.post(
            listing + "/" + tid + "/reply", params=p, json={"text": "test"}
        ).status_code
        == 404
    )
    assert c.get("/api/v1/conversations/" + tid + "/messages", params=p).is_success
    with Session(c.db) as db:
        thread = db.get(Thread, tid)
        assert thread is not None
        assert not thread.handoff


def test_worker_suspension_and_resume(widget, monkeypatch):
    c, p, *_ = widget
    monkeypatch.setattr(worker, "Session", sessionmaker(c.db))
    bid = p["business_id"]
    assert c.post(
        "/api/v1/knowledge/manual",
        params=p,
        json=dict(title="Policy", content="Two days"),
    ).is_success
    with Session(c.db) as db:
        biz = db.get(Business, bid)
        assert biz is not None
        biz.suspended_at = now()
        db.commit()
        assert not worker.run_once(bid)
        biz.suspended_at = None
        db.commit()
        assert worker.run_once(bid)


def test_deployment_config():
    assert container_qdrant_url("http://localhost:6333") == "http://qdrant:6333"
    url = "https://example.cloud.qdrant.io"
    assert container_qdrant_url(url) == url
    assert "COPY backend /" not in Path("backend/Dockerfile").read_text()
    assert "**/.env*" in Path(".dockerignore").read_text().splitlines()
    compose = Path("docker-compose.yml").read_text()
    assert compose.count("path: backend/.env") == 2 and "QDRANT_URL:" not in compose


def test_contact_saved_for_admin_only(widget):
    c, *_ = widget
    from backend.app.admin_auth import ph
    from backend.app.admin_models import PlatformAdmin

    data = dict(
        name="Dev", company="Shop", email="qa@example.org", message="Please call back"
    )
    assert c.post("/api/v1/public/contact", json=data).is_success
    assert c.get("/api/v1/admin/enquiries").status_code == 401
    with Session(c.db) as db:
        enquiry = db.scalar(select(Enquiry))
        assert enquiry is not None
        assert enquiry.message == data["message"]
        user = db.scalar(select(User))
        assert user is not None
        user.is_super_admin = True
        db.add(
            PlatformAdmin(
                name="QA Admin",
                email="qa-admin@example.org",
                password_hash=ph.hash("qa-admin-password-123"),
                role="owner",
                active=True,
            )
        )
        db.commit()
    # Legacy users.is_super_admin must still be denied without PlatformAdmin login
    assert c.get("/api/v1/admin/enquiries").status_code == 401
    assert (
        c.post(
            "/api/v1/admin/auth/login",
            json={"email": "qa-admin@example.org", "password": "qa-admin-password-123"},
        ).status_code
        == 200
    )
    row = c.get("/api/v1/admin/enquiries").json()[0]
    assert all(row[key] == value for key, value in data.items())


def test_gemini_timeout_retry(monkeypatch):
    import httpx2
    from google import genai
    from backend.app import gemini
    from contextlib import nullcontext

    calls = []

    def timeout(*args):
        calls.append(1)
        raise httpx2.ReadTimeout("private")

    monkeypatch.setattr(settings, "gemini_api_key", "test")
    monkeypatch.setattr(genai, "Client", lambda **kwargs: nullcontext())
    monkeypatch.setattr(gemini.time, "sleep", lambda _: None)
    with pytest.raises(gemini.ServiceError) as error:
        gemini.call("generation", "test", timeout)
    assert len(calls) == 2 and error.value.status == 504
    assert "private" not in str(error.value)


def test_team_access_ends_after_downgrade(widget):
    from .test_api import a, creds

    c, p, *_ = widget
    bid = p["business_id"]
    set_plan(c.db, bid)
    email = "staff@example.org"
    code = c.post("/api/v1/team/invite", params=p, json={"email": email}).json()
    c.post(a + "register", json=creds | {"email": email})
    assert c.post("/api/v1/team/accept", json=code).is_success
    assert c.get("/api/v1/conversations", params=p).is_success
    set_plan(c.db, bid, "free")
    assert c.get("/api/v1/conversations", params=p).status_code == 403


def test_cashfree_checkout_session_and_phone(widget, monkeypatch):
    import httpx

    c, params, *_ = widget
    monkeypatch.setattr(settings, "cashfree_app_id", "fixture")
    monkeypatch.setattr(settings, "cashfree_secret_key", "test_secret")
    monkeypatch.setattr(settings, "cashfree_env", "sandbox")
    path = "/api/v1/billing/checkout"
    request = dict(plan_code="growth", provider="cashfree")
    assert c.post(path, params=params, json=request).status_code == 422

    def create(self, url, *, headers, json):
        assert url == "https://sandbox.cashfree.com/pg/orders"
        assert json["customer_details"]["customer_phone"] == "1234567890"
        return httpx.Response(
            200,
            json={"order_id": json["order_id"], "payment_session_id": "session_test"},
        )

    with monkeypatch.context() as patch:
        patch.setattr(httpx.Client, "post", create)
        order = c.request(
            "POST", path, params=params, json=request | {"customer_phone": "1234567890"}
        )
    assert (
        order.json()["mode"] == "sandbox"
        and order.json()["payment_session_id"] == "session_test"
    )
    assert not order.json()["activated"] and "test_secret" not in order.text


def test_disallowed_channel_connections(widget):
    c, p, *_ = widget
    wa = dict(waba_id="waba-1", phone_number_id="phone-1", access_token="fixture")
    ig = dict(ig_account_id="ig-1", access_token="fixture")
    for name, data in [("whatsapp", wa), ("instagram", ig)]:
        assert (
            c.post(
                "/api/v1/channels/" + name + "/connect", params=p, json=data
            ).status_code
            == 403
        )
