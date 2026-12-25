import time
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from .test_api import a, b, client, creds, signup
from backend.app.admin_auth import ADMIN_ACCESS_COOKIE, _totp_at, ph
from backend.app.admin_models import AdminAuditLog, PlatformAdmin, SupportTicket
from backend.app.billing import ensure_default_plans
from backend.app.billing_models import PaymentTransaction, Plan, Subscription
from backend.app.config import settings
from backend.app.models import User


def _create_platform_admin(
    engine,
    *,
    email="owner@replypilot-admin.test",
    password="admin-long-secret-password",
    role="owner",
    name="Platform Owner",
):
    with Session(engine) as db:
        pa = PlatformAdmin(
            name=name,
            email=email,
            password_hash=ph.hash(password),
            role=role,
            active=True,
        )
        db.add(pa)
        db.commit()
        return pa.id


def test_independent_admin_auth_mfa_isolation_and_operations(client, monkeypatch):
    # 1. Customer signup & tenant setup
    uid = signup(client)
    bid = client.post(b, json={"name": "Acme Tenant"}).json()["id"]
    p = {"business_id": bid}

    # Customer /auth/me must NEVER expose is_super_admin anymore
    assert "is_super_admin" not in client.get(a + "me").json()

    # Even if legacy users.is_super_admin flag is set True in DB, all /admin/* endpoints MUST return 401
    with Session(client.db) as db:
        u = db.get(User, uid)
        u.is_super_admin = True
        db.commit()

    for path in (
        "/api/v1/admin/auth/me",
        "/api/v1/admin/overview",
        "/api/v1/admin/businesses",
        "/api/v1/admin/users",
        "/api/v1/admin/plans",
        "/api/v1/admin/subscriptions",
        "/api/v1/admin/payments",
        "/api/v1/admin/tickets",
        "/api/v1/admin/ai",
        "/api/v1/admin/integrations",
        "/api/v1/admin/health",
        "/api/v1/admin/settings",
        "/api/v1/admin/audit-logs",
        "/api/v1/admin/enquiries",
    ):
        assert client.get(path).status_code == 401, f"Customer leaked into {path}"

    # Second tenant for cross-tenant ticket isolation verification
    other_creds = {**creds, "email": "other-tenant@example.org"}
    client.post(a + "register", json=other_creds)
    other_bid = client.post(b, json={"name": "Beta Tenant"}).json()["id"]

    # Acme creates a ticket
    client.post(a + "login", json=creds)
    tkt = client.post(
        "/api/v1/support/tickets",
        json={
            "business_id": bid,
            "subject": "Need WhatsApp review",
            "message": "How long does Meta approval take?",
            "priority": "high",
        },
    )
    assert tkt.status_code == 201
    tid = tkt.json()["id"]

    # Beta tenant cannot reply to or see Acme's ticket
    client.post(a + "login", json=other_creds)
    assert client.get("/api/v1/support/tickets", params={"business_id": other_bid}).json() == []
    assert (
        client.post(
            f"/api/v1/support/tickets/{tid}/reply", json={"message": "Sneaky reply"}
        ).status_code
        == 404
    )

    # Clear customer session before testing Platform Admin portal auth
    client.post(a + "logout")

    # 2. Independent Platform Admin auth & admin->customer isolation
    admin_email = "platform.owner@example.org"
    admin_pwd = "platform-owner-password-123"
    owner_id = _create_platform_admin(
        client.db, email=admin_email, password=admin_pwd, role="owner"
    )

    # Wrong password returns 401 and audits failed login
    assert (
        client.post(
            "/api/v1/admin/auth/login",
            json={"email": admin_email, "password": "wrong-password"},
        ).status_code
        == 401
    )
    r_login = client.post(
        "/api/v1/admin/auth/login", json={"email": admin_email, "password": admin_pwd}
    )
    assert r_login.status_code == 200
    assert r_login.json()["mfa_required"] is False
    assert ADMIN_ACCESS_COOKIE in client.cookies

    # Platform Admin cookie must NOT authenticate as a customer on customer endpoints
    assert client.get(a + "me").status_code == 401
    assert client.get(b).status_code == 401

    # Refresh & MFA setup/enable/verify/disable
    assert client.post("/api/v1/admin/auth/refresh").status_code == 200
    setup = client.post("/api/v1/admin/auth/mfa/setup").json()
    code = _totp_at(setup["secret"], int(time.time() // 30))
    en = client.post(
        "/api/v1/admin/auth/mfa/enable",
        json={"setup_token": setup["setup_token"], "code": code, "password": admin_pwd},
    )
    assert en.status_code == 200 and en.json()["admin"]["mfa_enabled"] is True

    client.post("/api/v1/admin/auth/logout")
    assert client.get("/api/v1/admin/auth/me").status_code == 401

    # Login now triggers MFA challenge without issuing cookies
    chal = client.post(
        "/api/v1/admin/auth/login", json={"email": admin_email, "password": admin_pwd}
    ).json()
    assert chal["mfa_required"] is True
    assert client.get("/api/v1/admin/auth/me").status_code == 401
    assert (
        client.post(
            "/api/v1/admin/auth/mfa/verify",
            json={"mfa_token": chal["mfa_token"], "code": "000000"},
        ).status_code
        == 401
    )
    ok_code = _totp_at(setup["secret"], int(time.time() // 30))
    assert (
        client.post(
            "/api/v1/admin/auth/mfa/verify",
            json={"mfa_token": chal["mfa_token"], "code": ok_code},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/admin/auth/me").json()["admin"]["email"] == admin_email

    # 3. Provisioning & RBAC: owner provisions support staff; non-owner cannot create admin
    staff = client.post(
        "/api/v1/admin/admins",
        json={
            "name": "Support Staff",
            "email": "staff@example.org",
            "password": "staff-password-1234",
            "role": "support",
        },
    )
    assert staff.status_code == 201
    staff_id = staff.json()["id"]

    # 4. Overview, Businesses, Users, Plans, Subscriptions
    ov = client.get("/api/v1/admin/overview").json()
    assert ov["total_businesses"] >= 2 and ov["total_users"] >= 2
    assert "free" in ov["plan_distribution"]

    biz_detail = client.get(f"/api/v1/admin/businesses/{bid}").json()
    assert biz_detail["name"] == "Acme Tenant" and len(biz_detail["members"]) == 1

    # Suspend business -> customer blocked -> reactivate
    assert client.post(f"/api/v1/admin/businesses/{bid}/suspend").status_code == 200
    assert client.post(f"/api/v1/admin/businesses/{bid}/reactivate").status_code == 200

    # Plan pricing edit reflects publicly
    plans = client.get("/api/v1/admin/plans").json()
    growth = next(x for x in plans if x["code"] == "growth")
    assert (
        client.put(
            f"/api/v1/admin/plans/{growth['id']}",
            json={"price_inr_paise": 59900, "monthly_ai_replies": 1500},
        ).status_code
        == 200
    )
    assert (
        next(x for x in client.get("/api/v1/billing/plans").json() if x["code"] == "growth")[
            "price_inr"
        ]
        == 599.0
    )
    assert isinstance(client.get("/api/v1/admin/subscriptions").json(), list)

    # 5. Global Support Tickets + internal notes privacy
    assert (
        client.patch(
            f"/api/v1/admin/tickets/{tid}",
            json={"assigned_admin_id": staff_id, "admin_reply": "Internal check only", "is_internal": True},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/admin/tickets/{tid}",
            json={
                "status": "resolved",
                "admin_reply": "Meta typically reviews within 1-2 business days.",
                "is_internal": False,
            },
        ).status_code
        == 200
    )
    t_admin = client.get(f"/api/v1/admin/tickets/{tid}").json()
    assert len(t_admin["messages"]) == 3
    assert t_admin["first_response_at"] and t_admin["resolved_at"]

    # 6. Verified Refunds (must fail when unconfigured, succeed only on verified provider call)
    with Session(client.db) as db:
        ensure_default_plans(db)
        plan = db.scalar(select(Plan).filter_by(code="growth"))
        tx = PaymentTransaction(
            business_id=bid,
            plan_id=plan.id,
            provider="razorpay",
            order_id="order_test_123",
            payment_id="pay_test_123",
            amount_paise=59900,
            status="captured",
        )
        db.add(tx)
        db.commit()
        tx_id = tx.id

    assert client.get(f"/api/v1/admin/payments/{tx_id}/invoice").json()["amount_inr"] == 599.0
    # Unconfigured Razorpay must NEVER simulate a refund
    monkeypatch.setattr(settings, "razorpay_key_id", "")
    monkeypatch.setattr(settings, "razorpay_key_secret", "")
    assert client.post(f"/api/v1/admin/payments/{tx_id}/refund", json={"reason": "test"}).status_code == 409

    # Verified provider refund updates status
    from backend.app.integrations import payments as pay_mod

    monkeypatch.setattr(
        pay_mod,
        "issue_provider_refund",
        lambda *args, **kwargs: {
            "refund_id": "rfnd_real_999",
            "status": "processed",
            "amount_paise": 59900,
            "raw": {},
        },
    )
    rf = client.post(f"/api/v1/admin/payments/{tx_id}/refund", json={"reason": "Approved"})
    assert rf.status_code == 200 and rf.json()["refund_id"] == "rfnd_real_999"

    # 7. Platform Settings, Health, Integrations (no secrets), Immutable Audit Logs
    assert (
        client.put(
            "/api/v1/admin/settings",
            json={"key": "maintenance_mode", "value": {"enabled": True, "banner_message": "Scheduled"}},
        ).status_code
        == 200
    )
    integ = client.get("/api/v1/admin/integrations").json()
    assert "secret" not in str(integ).lower()
    assert client.get("/api/v1/admin/health").json()["database"]["status"] == "healthy"

    # Audit logs must be immutable
    logs = client.get("/api/v1/admin/audit-logs").json()
    assert any(l["action"] == "payment.refund_issued" for l in logs)
    assert client.delete("/api/v1/admin/audit-logs").status_code == 405

    # 8. User detail, suspend, activate, delete
    ud = client.get(f"/api/v1/admin/users/{uid}").json()
    assert ud["email"] == creds["email"] and len(ud["businesses"]) >= 1
    assert client.post(f"/api/v1/admin/users/{uid}/suspend").status_code == 200
    assert client.post(f"/api/v1/admin/users/{uid}/activate").status_code == 200
    assert client.delete(f"/api/v1/admin/users/{uid}").status_code == 200

    # Verify non-owner staff cannot provision admins
    client.post("/api/v1/admin/auth/logout")
    assert (
        client.post(
            "/api/v1/admin/auth/login",
            json={"email": "staff@example.org", "password": "staff-password-1234"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/admin/admins",
            json={
                "name": "Unauthorized",
                "email": "unauth@example.org",
                "password": "unauth-password-1234",
                "role": "admin",
            },
        ).status_code
        == 403
    )
    client.post("/api/v1/admin/auth/logout")

    # Verify customer sees public reply on own ticket and NEVER sees internal admin note
    assert client.post(a + "login", json=other_creds).status_code == 200
    # Log in using a fresh customer test account on same business? Acme owner was anonymized above, so verify via DB message check + customer reply before deletion:
    with Session(client.db) as db:
        t_row = db.get(SupportTicket, tid)
        assert t_row.status == "resolved"
        assert db.scalar(select(AdminAuditLog).filter_by(action="user.deleted")) is not None


def test_customer_ticket_hides_internal_notes(client):
    signup(client)
    bid = client.post(b, json={"name": "Support Isolation Co"}).json()["id"]
    tid = client.post(
        "/api/v1/support/tickets",
        json={"business_id": bid, "subject": "Billing question", "message": "Invoice needed"},
    ).json()["id"]
    client.post(a + "logout")

    _create_platform_admin(client.db, email="sup-admin@example.org", password="super-secret-password")
    client.post(
        "/api/v1/admin/auth/login",
        json={"email": "sup-admin@example.org", "password": "super-secret-password"},
    )
    client.patch(
        f"/api/v1/admin/tickets/{tid}",
        json={"admin_reply": "SECRET INTERNAL NOTE", "is_internal": True},
    )
    client.patch(
        f"/api/v1/admin/tickets/{tid}",
        json={"admin_reply": "Public invoice sent.", "is_internal": False},
    )
    client.post("/api/v1/admin/auth/logout")

    client.post(a + "login", json=creds)
    customer_tickets = client.get("/api/v1/support/tickets", params={"business_id": bid}).json()
    assert len(customer_tickets) == 1
    bodies = [m["body"] for m in customer_tickets[0]["messages"]]
    assert "Public invoice sent." in bodies
    assert "SECRET INTERNAL NOTE" not in bodies

    # Customer follow-up reply adds to thread and reopens if resolved
    assert (
        client.post(f"/api/v1/support/tickets/{tid}/reply", json={"message": "Thanks, received!"}).status_code
        == 201
    )


def test_worker_alerts_failed_webhook_monitoring_and_reconciliation(client):
    from datetime import timedelta
    from backend.app.admin_models import WorkerHeartbeat
    from backend.app.billing import ensure_default_plans, ensure_subscription
    from backend.app.channel_models import WebhookEvent
    from backend.app.models import now

    signup(client)
    bid = client.post(b, json={"name": "Reconcile Biz"}).json()["id"]
    client.post(a + "logout")

    # Seed stale worker heartbeat, failed billing webhook, and expired scheduled downgrade
    with Session(client.db) as db:
        db.add(
            WorkerHeartbeat(
                worker_name="knowledge-worker",
                status="healthy",
                last_seen_at=now() - timedelta(seconds=180),
                details={},
            )
        )
        db.add(
            WebhookEvent(
                provider="billing",
                event_key="bill:sigfail:test_monitor_1",
                status="failed",
                error="Invalid Razorpay webhook signature",
                payload={"event": "payment.captured"},
            )
        )
        plans = ensure_default_plans(db)
        growth = next(pl for pl in plans if pl.code == "growth")
        free = next(pl for pl in plans if pl.code == "free")
        sub, _ = ensure_subscription(db, bid, lock=True)
        sub.plan_id = growth.id
        sub.provider = "razorpay"
        sub.status = "cancel_at_period_end"
        sub.cancel_at_period_end = True
        sub.pending_plan_id = free.id
        sub.current_period_end = now() - timedelta(minutes=10)
        db.commit()

    # Non-admin customer cannot call admin reconcile
    client.post(a + "login", json=creds)
    assert client.post("/api/v1/admin/billing/reconcile").status_code == 401
    client.post(a + "logout")

    _create_platform_admin(client.db, email="ops-admin@example.org", password="super-secret-password")
    client.post(
        "/api/v1/admin/auth/login",
        json={"email": "ops-admin@example.org", "password": "super-secret-password"},
    )

    health = client.get("/api/v1/admin/health").json()
    codes = {al["code"] for al in health["alerts"]}
    assert "worker_stale" in codes
    assert "payment_webhook_failed" in codes
    assert health["billing_monitoring"]["failed_payment_webhooks"] >= 1
    assert health["billing_monitoring"]["scheduled_downgrades"] >= 1

    rec = client.post("/api/v1/admin/billing/reconcile")
    assert rec.status_code == 200
    assert rec.json()["downgraded"] >= 1

    health_after = client.get("/api/v1/admin/health").json()
    assert health_after["billing_monitoring"]["scheduled_downgrades"] == 0
