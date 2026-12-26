import hashlib
import hmac
import json
from datetime import timedelta
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session
from .test_api import a, b, client, creds, signup
from .test_widget import widget
from backend.app import billing as billing_mod
from backend.app import rag
from backend.app.billing_models import PaymentTransaction, Plan, Subscription, UsageRecord
from backend.app.config import settings
from backend.app.integrations import payments
from backend.app.models import Member, now


def _rzp_sign(body: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def test_billing_plans_unconfigured_checkout_and_permissions(client):
    signup(client)
    bid = client.post(b, json={"name": "Billing Biz"}).json()["id"]
    p = {"business_id": bid}

    plans = client.get("/api/v1/billing/plans").json()
    assert [x["code"] for x in plans] == ["free", "growth", "business", "agency"]

    sub = client.get("/api/v1/billing/subscription", params=p).json()
    assert sub["subscription"]["plan"]["code"] == "free"
    assert sub["gateway_configured"] is False

    # Paid checkout must fail cleanly when no gateway keys are configured
    res = client.post("/api/v1/billing/checkout", params=p, json={"plan_code": "growth"})
    assert res.status_code == 409

    # Support agent cannot access billing
    agent_uid = client.post(a + "register", json={**creds, "email": "bill-agent@example.org"}).json()["id"]
    other_bid = client.post(b, json={"name": "Other Billing"}).json()["id"]
    assert client.get("/api/v1/billing/subscription", params=p).status_code == 404
    with Session(client.db) as db:
        db.add(Member(business_id=bid, user_id=agent_uid, role="agent"))
        db.commit()
    assert client.get("/api/v1/billing/subscription", params=p).status_code == 403
    assert client.post("/api/v1/billing/checkout", params=p, json={"plan_code": "free"}).status_code == 403


def test_billing_webhooks_dedup_failure_expiry_and_quota(widget, monkeypatch):
    c, p, bot, post = widget
    bid = p["business_id"]

    monkeypatch.setattr(settings, "razorpay_key_id", "rzp_test_123")
    monkeypatch.setattr(settings, "razorpay_key_secret", "rzp_sec_123")
    monkeypatch.setattr(settings, "razorpay_webhook_secret", "rzp_wh_123")
    monkeypatch.setattr(
        payments,
        "create_order",
        lambda **kw: {
            "provider": "razorpay",
            "order_id": "order_test_001",
            "amount_paise": kw["amount_paise"],
            "currency": "INR",
            "key_id": "rzp_test_123",
        },
    )

    order = c.post("/api/v1/billing/checkout", params=p, json={"plan_code": "growth"}).json()
    assert order["order_id"] == "order_test_001" and order["activated"] is False

    # Frontend cannot forge payment verification with bad signature
    assert (
        c.post(
            "/api/v1/billing/verify",
            params=p,
            json={"order_id": "order_test_001", "payment_id": "pay_1", "signature": "bad_sig_00"},
        ).status_code
        == 403
    )

    # Failed payment webhook transitions subscription to past_due
    fail_body = json.dumps(
        {
            "event": "payment.failed",
            "payload": {"payment": {"entity": {"id": "pay_fail_1", "order_id": "order_test_001"}}},
        }
    ).encode()
    assert (
        c.post(
            "/api/v1/billing/webhook",
            content=fail_body,
            headers={"content-type": "application/json", "x-razorpay-signature": "invalid"},
        ).status_code
        == 403
    )
    assert (
        c.post(
            "/api/v1/billing/webhook",
            content=fail_body,
            headers={
                "content-type": "application/json",
                "x-razorpay-signature": _rzp_sign(fail_body, "rzp_wh_123"),
            },
        ).status_code
        == 200
    )
    sub_after_fail = c.get("/api/v1/billing/subscription", params=p).json()
    assert sub_after_fail["transactions"][0]["status"] == "failed"
    assert sub_after_fail["subscription"]["plan"]["code"] == "free"

    # Successful payment webhook activates Growth plan and creates invoice
    ok_body = json.dumps(
        {
            "event": "payment.captured",
            "payload": {"payment": {"entity": {"id": "pay_ok_1", "order_id": "order_test_001", "status": "captured", "captured": True, "amount": 49900, "currency": "INR"}}},
        }
    ).encode()
    sig = _rzp_sign(ok_body, "rzp_wh_123")
    assert (
        c.post(
            "/api/v1/billing/webhook",
            content=ok_body,
            headers={"content-type": "application/json", "x-razorpay-signature": sig},
        ).status_code
        == 200
    )
    # Duplicate webhook ignored
    dup = c.post(
        "/api/v1/billing/webhook",
        content=ok_body,
        headers={"content-type": "application/json", "x-razorpay-signature": sig},
    )
    assert dup.status_code == 200 and dup.json().get("duplicate") is True

    sub_data = c.get("/api/v1/billing/subscription", params=p).json()
    assert sub_data["subscription"]["plan"]["code"] == "growth"
    assert sub_data["subscription"]["status"] == "active"
    tx_id = sub_data["transactions"][0]["id"]
    inv = c.get(f"/api/v1/billing/invoices/{tx_id}", params=p)
    assert inv.status_code == 200 and inv.json()["amount_inr"] == 499.0

    # Cancel renewal
    assert c.post("/api/v1/billing/cancel", params=p).json()["cancel_at_period_end"] is True

    # Failed renewal payment on active paid plan moves subscription to past_due
    monkeypatch.setattr(
        payments,
        "create_order",
        lambda **kw: {
            "provider": "razorpay",
            "order_id": "order_renew_002",
            "amount_paise": kw["amount_paise"],
            "currency": "INR",
            "key_id": "rzp_test_123",
        },
    )
    c.post("/api/v1/billing/checkout", params=p, json={"plan_code": "business"})
    renew_fail = json.dumps(
        {
            "event": "payment.failed",
            "payload": {"payment": {"entity": {"id": "pay_fail_2", "order_id": "order_renew_002"}}},
        }
    ).encode()
    assert (
        c.post(
            "/api/v1/billing/webhook",
            content=renew_fail,
            headers={
                "content-type": "application/json",
                "x-razorpay-signature": _rzp_sign(renew_fail, "rzp_wh_123"),
            },
        ).status_code
        == 200
    )
    assert c.get("/api/v1/billing/subscription", params=p).json()["subscription"]["status"] == "past_due"

    # Usage quota enforcement blocks AI reply when limit is reached
    c.put("/api/v1/ai/assistant", params=p, json={"enabled": True})
    with Session(c.db) as db:
        u = billing_mod.get_usage(db, bid)
        u.ai_replies = 1000  # Growth limit
        db.commit()

    def should_not_call_rag(*args):
        raise AssertionError("RAG should not run once monthly quota is exhausted")

    monkeypatch.setattr(rag, "answer", should_not_call_rag)
    token = post("session").json()["token"]
    chat = post("message", dict(token=token, request_id=str(uuid4()), text="Hello")).json()
    assert chat["handoff"] is True and len(chat["messages"]) == 1

    # Expired subscription transitions to grace then expired
    with Session(c.db) as db:
        sub = db.scalar(select(Subscription).filter_by(business_id=bid))
        assert sub is not None
        sub.cancel_at_period_end = False
        sub.current_period_end = now() - timedelta(days=5)
        sub.grace_until = now() - timedelta(days=1)
        sub.status = "grace"
        db.commit()
    assert c.get("/api/v1/billing/subscription", params=p).json()["subscription"]["status"] == "expired"


def test_downgrade_protection_lifecycle_worker_and_tenant_isolation(client, monkeypatch):
    signup(client)
    bid = client.post(b, json={"name": "Lifecycle Biz"}).json()["id"]
    p = {"business_id": bid}

    monkeypatch.setattr(settings, "razorpay_key_id", "rzp_test_123")
    monkeypatch.setattr(settings, "razorpay_key_secret", "rzp_sec_123")
    monkeypatch.setattr(settings, "razorpay_webhook_secret", "rzp_wh_123")

    order_seq = iter(["order_lc_1", "order_lc_2", "order_lc_3"])
    monkeypatch.setattr(
        payments,
        "create_order",
        lambda **kw: {
            "provider": "razorpay",
            "order_id": next(order_seq),
            "amount_paise": kw["amount_paise"],
            "currency": "INR",
            "key_id": "rzp_test_123",
        },
    )

    # 1. Open checkout sets pending_payment; failed payment never activates Growth
    ord1 = client.post("/api/v1/billing/checkout", params=p, json={"plan_code": "growth"}).json()
    assert ord1["order_id"] == "order_lc_1"
    assert client.get("/api/v1/billing/subscription", params=p).json()["subscription"]["status"] == "pending_payment"

    fail_wh = json.dumps(
        {"event": "payment.failed", "payload": {"payment": {"entity": {"id": "pay_fail_lc", "order_id": "order_lc_1"}}}}
    ).encode()
    assert client.post(
        "/api/v1/billing/webhook",
        content=fail_wh,
        headers={"content-type": "application/json", "x-razorpay-signature": _rzp_sign(fail_wh, "rzp_wh_123")},
    ).status_code == 200
    after_fail = client.get("/api/v1/billing/subscription", params=p).json()["subscription"]
    assert after_fail["plan"]["code"] == "free" and after_fail["status"] == "active"

    # 2. Verified Razorpay webhook activates Growth; duplicate webhook is ignored
    ord2 = client.post("/api/v1/billing/checkout", params=p, json={"plan_code": "growth"}).json()
    ok_wh = json.dumps(
        {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_ok_lc",
                        "order_id": ord2["order_id"],
                        "status": "captured",
                        "captured": True,
                        "amount": 49900,
                        "currency": "INR",
                    }
                }
            },
        }
    ).encode()
    sig2 = _rzp_sign(ok_wh, "rzp_wh_123")
    assert client.post("/api/v1/billing/webhook", content=ok_wh, headers={"content-type": "application/json", "x-razorpay-signature": sig2}).status_code == 200
    assert client.post("/api/v1/billing/webhook", content=ok_wh, headers={"content-type": "application/json", "x-razorpay-signature": sig2}).json()["duplicate"] is True

    # 3. Active Growth does not trigger duplicate Rs.499 checkout, while upgrade to Business is allowed
    assert client.post("/api/v1/billing/checkout", params=p, json={"plan_code": "growth"}).status_code == 409
    assert client.post("/api/v1/billing/checkout", params=p, json={"plan_code": "business"}).status_code == 200

    # 4. Clicking Switch to Free or calling downgrade without confirmation never downgrades immediately
    assert client.post("/api/v1/billing/checkout", params=p, json={"plan_code": "free"}).status_code == 409
    assert client.post("/api/v1/billing/downgrade", params=p, json={"confirm": False}).status_code == 422
    assert client.get("/api/v1/billing/subscription", params=p).json()["subscription"]["plan"]["code"] == "growth"

    # 5. Confirmed downgrade schedules period-end transition and keeps Growth features until expiry
    dg = client.post("/api/v1/billing/downgrade", params=p, json={"confirm": True})
    assert dg.status_code == 200 and dg.json()["scheduled"] is True
    # Duplicate downgrade request is idempotent
    dg2 = client.post("/api/v1/billing/downgrade", params=p, json={"confirm": True})
    assert dg2.status_code == 200 and dg2.json()["effective_at"] == dg.json()["effective_at"]

    sub_dg = client.get("/api/v1/billing/subscription", params=p).json()["subscription"]
    assert sub_dg["status"] == "cancel_at_period_end"
    assert sub_dg["cancel_at_period_end"] is True
    assert sub_dg["plan"]["code"] == "growth"
    assert sub_dg["pending_plan"]["code"] == "free"

    with Session(client.db) as db:
        assert billing_mod.has_feature(db, bid, "whatsapp") is True
        assert billing_mod.check_ai_quota(db, bid, channel="whatsapp")[0] is True
        # Background processor never downgrades while period is still active
        assert billing_mod.process_scheduled_downgrades(db) == 0

    # 6. Customer can cancel a scheduled downgrade ("Keep my current plan")
    keep = client.post("/api/v1/billing/cancel-downgrade", params=p)
    assert keep.status_code == 200 and keep.json()["cancel_at_period_end"] is False
    sub_kept = client.get("/api/v1/billing/subscription", params=p).json()["subscription"]
    assert sub_kept["status"] == "active" and sub_kept["pending_plan"] is None

    # 7. Tenant B cannot manage Tenant A's subscription
    client.post(a + "register", json={**creds, "email": "tenantb_bill@example.org"})
    assert client.post("/api/v1/billing/downgrade", params=p, json={"confirm": True}).status_code == 404
    assert client.post("/api/v1/billing/cancel-downgrade", params=p).status_code == 404

    # 8. Re-schedule as owner, advance past period end, and verify worker executes downgrade idempotently
    with Session(client.db) as db:
        sub = db.scalar(select(Subscription).filter_by(business_id=bid))
        free = db.scalar(select(Plan).filter_by(code="free"))
        assert sub is not None and free is not None
        sub.cancel_at_period_end = True
        sub.pending_plan_id = free.id
        sub.status = "cancel_at_period_end"
        sub.current_period_end = now() - timedelta(minutes=5)
        db.commit()
        assert billing_mod.process_scheduled_downgrades(db) == 1
        assert billing_mod.process_scheduled_downgrades(db) == 0
        db.commit()
        sub_after = db.scalar(select(Subscription).filter_by(business_id=bid))
        assert sub_after is not None
        assert sub_after.plan_id == free.id
        assert sub_after.status == "active"
        assert sub_after.cancel_at_period_end is False
        assert billing_mod.has_feature(db, bid, "whatsapp") is False


def test_invoice_paid_pending_failed_and_isolation(client, monkeypatch):
    from backend.app import billing as billing_mod
    from backend.app.billing_models import PaymentTransaction
    from backend.app.integrations import payments

    monkeypatch.setattr(billing_mod.settings, "razorpay_key_id", "rzp_test_inv")
    monkeypatch.setattr(billing_mod.settings, "razorpay_key_secret", "rzp_sec_inv")
    monkeypatch.setattr(billing_mod.settings, "razorpay_webhook_secret", "rzp_wh_inv")
    counter = {"n": 0}

    def fake_order(**kw):
        counter["n"] += 1
        return {
            "provider": "razorpay",
            "order_id": f"order_inv_{counter['n']}",
            "amount_paise": kw["amount_paise"],
            "currency": "INR",
            "key_id": "rzp_test_inv",
        }

    monkeypatch.setattr(payments, "create_order", fake_order)

    a = "/api/v1/auth/"
    creds = {"email": "inv_owner@example.org", "password": "Password123!", "name": "Inv Owner"}
    client.post(a + "register", json=creds)
    client.post(a + "login", json={"email": creds["email"], "password": creds["password"]})
    bid = client.post(
        "/api/v1/businesses",
        json={"name": "Invoice Store", "contact_email": "billing@invoicestore.test", "address": "Chennai", "country": "India"},
    ).json()["id"]
    p = {"business_id": bid}

    # 1. Pending (created) invoice
    ord_pending = client.post("/api/v1/billing/checkout", params=p, json={"plan_code": "growth"}).json()
    with Session(client.db) as db:
        tx_pending = db.scalar(select(PaymentTransaction).filter_by(order_id=ord_pending["order_id"]))
        assert tx_pending is not None
        pending_id = tx_pending.id

    inv_pending = client.get(f"/api/v1/billing/invoices/{pending_id}", params=p)
    assert inv_pending.status_code == 200
    jp = inv_pending.json()
    assert jp["status"] == "created"
    assert jp["status_label"] == "PENDING"
    assert jp["invoice_title"] == "INVOICE"
    assert jp["amount_inr"] == 499.0
    assert jp["tax_inr"] is None
    assert jp["paid_at"] is None
    assert jp["customer"]["name"] == "Invoice Store"
    assert jp["customer"]["email"] == "billing@invoicestore.test"
    assert "Chennai" in (jp["customer"]["address"] or "")
    assert len(jp["items"]) == 1 and jp["items"][0]["quantity"] == 1

    # 2. Paid invoice via verified Razorpay webhook
    wh_body = json.dumps(
        {
            "event": "payment.captured",
            "payload": {
                "payment": {
                    "entity": {
                        "id": "pay_inv_ok",
                        "order_id": ord_pending["order_id"],
                        "status": "captured",
                        "captured": True,
                        "amount": 49900,
                        "currency": "INR",
                        "method": "upi",
                    }
                }
            },
        }
    ).encode()
    assert client.post(
        "/api/v1/billing/webhook",
        content=wh_body,
        headers={"content-type": "application/json", "x-razorpay-signature": _rzp_sign(wh_body, "rzp_wh_inv")},
    ).status_code == 200

    inv_paid = client.get(f"/api/v1/billing/invoices/{pending_id}", params=p)
    assert inv_paid.status_code == 200
    jpaid = inv_paid.json()
    assert jpaid["status"] == "paid"
    assert jpaid["status_label"] == "PAID"
    assert jpaid["payment_id"] == "pay_inv_ok"
    assert jpaid["payment_method"] == "UPI"
    assert jpaid["paid_at"] is not None
    assert jpaid["total_inr"] == 499.0

    # 3. Failed invoice
    ord_fail = client.post("/api/v1/billing/checkout", params=p, json={"plan_code": "business"}).json()
    with Session(client.db) as db:
        tx_fail = db.scalar(select(PaymentTransaction).filter_by(order_id=ord_fail["order_id"]))
        assert tx_fail is not None
        tx_fail.status = "failed"
        fail_id = tx_fail.id
        db.commit()

    inv_fail = client.get(f"/api/v1/billing/invoices/{fail_id}", params=p)
    assert inv_fail.status_code == 200
    assert inv_fail.json()["status_label"] == "FAILED"
    assert inv_fail.json()["paid_at"] is None

    # 4. Cross-tenant isolation: Tenant B cannot view Tenant A's invoice
    client.post(a + "register", json={**creds, "email": "inv_tenantb@example.org"})
    assert client.get(f"/api/v1/billing/invoices/{pending_id}", params=p).status_code == 404


def test_business_creation_limits_by_plan(client):
    from backend.app.billing import ensure_default_plans, ensure_subscription

    a = "/api/v1/auth/"
    creds = {"email": "bizlimit@example.org", "password": "Password123!", "name": "Biz Limit"}
    client.post(a + "register", json=creds)
    client.post(a + "login", json={"email": creds["email"], "password": creds["password"]})

    # 0 businesses -> can create 1st (Free)
    q0 = client.get("/api/v1/businesses/quota").json()
    assert q0["owned_businesses"] == 0 and q0["business_limit"] == 1 and q0["can_create"] is True

    b1 = client.post("/api/v1/businesses", json={"name": "Biz 1"})
    assert b1.status_code == 201
    bid1 = b1.json()["id"]

    # Free tier -> only 1 business allowed
    q1 = client.get("/api/v1/businesses/quota").json()
    assert q1["owned_businesses"] == 1 and q1["business_limit"] == 1 and q1["can_create"] is False
    assert client.post("/api/v1/businesses", json={"name": "Biz 2"}).status_code == 403

    def _set_plan(code: str):
        with Session(client.db) as db:
            plans = {pl.code: pl for pl in ensure_default_plans(db)}
            sub, _ = ensure_subscription(db, bid1)
            sub.plan_id = plans[code].id
            sub.status = "active"
            db.commit()

    # Growth tier -> up to 3 businesses allowed
    _set_plan("growth")
    assert client.get("/api/v1/businesses/quota").json()["business_limit"] == 3
    for i in (2, 3):
        assert client.post("/api/v1/businesses", json={"name": f"Biz {i}"}).status_code == 201
    assert client.post("/api/v1/businesses", json={"name": "Biz 4"}).status_code == 403

    # Business tier -> up to 6 businesses allowed
    _set_plan("business")
    assert client.get("/api/v1/businesses/quota").json()["business_limit"] == 6
    for i in (4, 5, 6):
        assert client.post("/api/v1/businesses", json={"name": f"Biz {i}"}).status_code == 201
    assert client.post("/api/v1/businesses", json={"name": "Biz 7"}).status_code == 403

    # Agency tier -> up to 10 businesses allowed
    _set_plan("agency")
    assert client.get("/api/v1/businesses/quota").json()["business_limit"] == 10
    for i in (7, 8, 9, 10):
        assert client.post("/api/v1/businesses", json={"name": f"Biz {i}"}).status_code == 201
    assert client.post("/api/v1/businesses", json={"name": "Biz 11"}).status_code == 403
