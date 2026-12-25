"""End-to-end Chrome verification of public pages, Phases 7-12 dashboard views, and Super Admin."""

import secrets
import threading
import time
from uuid import uuid4
from playwright.sync_api import sync_playwright, expect
from sqlalchemy import delete, select
from backend.app.admin_models import Enquiry
import uvicorn
from backend.app.config import settings
from backend.app.database import Session
from backend.app.main import app
from backend.app.models import Audit, Business, User

settings.origin = "http://127.0.0.1:8129"
settings.smtp_host = ""
settings.razorpay_key_id = ""
settings.razorpay_key_secret = ""
settings.cashfree_app_id = ""
settings.cashfree_secret_key = ""
email = uuid4().hex + "@example.org"
biz_name = "Phase12 QA " + uuid4().hex
uid = None


def run_browser(browser):
    global uid
    page = browser.new_page(viewport={"width": 1380, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(12000)

    # 1. Public pages
    for route, text in [
        ("#home", "Your business."),
        ("#features", "Omnichannel AI customer support"),
        ("#how", "How ReplyPilot works"),
        ("#pricing", "Transparent monthly pricing"),
        ("#about", "About ReplyPilot"),
        ("#faq", "Frequently asked questions"),
        ("#privacy", "Privacy Policy"),
        ("#terms", "Terms and Conditions"),
    ]:
        page.goto(settings.origin + "/" + route)
        expect(page.locator("#app")).to_contain_text(text)

    page.goto(settings.origin + "/#contact")
    page.fill("[name=name]", "Ananya Kumar")
    page.fill("[name=email]", email)
    page.fill("[name=message]", "Looking for Business plan details.")
    page.click("#pub-contact button")
    expect(page.locator("#notice")).to_contain_text("Enquiry received")

    # 2. Register & create business
    page.goto(settings.origin + "/#register")
    page.fill("[name=name]", "Vikram Nair")
    page.fill("[name=email]", email)
    page.fill("[name=password]", secrets.token_urlsafe(22))
    page.click("form button")
    page.click(".banner a")
    uid = page.request.get(settings.origin + "/api/v1/auth/me").json()["id"]

    page.fill("[name=name]", biz_name)
    page.click("form button")
    page.wait_for_selector(".banner")

    for _ in range(2):
        page.click('aside a[href="#inbox"]')
        expect(page.locator("#live")).to_contain_text("Live")
        page.click('aside a[href="#contacts"]')
        expect(page.locator("#directory")).to_contain_text("No contacts found")

    # 3. Channels (WhatsApp & Instagram unconfigured state shown honestly)
    page.click('aside a[href="#channels"]')
    expect(page.locator("#wa-panel")).to_contain_text("Unconfigured")
    expect(page.locator("#ig-panel")).to_contain_text("Unconfigured")

    # 4. Leads & CRM
    page.click('aside a[href="#leads"]')
    page.click("#new-lead-box summary")
    page.fill('#lead-create [name="name"]', "Rohan Verma")
    page.fill('#lead-create [name="email"]', "rohan@example.org")
    page.click('#lead-create button')
    expect(page.locator("#lead-list")).to_contain_text("Rohan Verma")

    # 5. Unanswered, Analytics (Chart.js), Notifications, Billing, Support, Account
    page.click('aside a[href="#unanswered"]')
    expect(page.locator("#app")).to_contain_text("Unanswered questions")

    page.click('aside a[href="#analytics"]')
    expect(page.locator("#an-kpis")).to_contain_text("Leads / Converted")
    expect(page.locator("#ch-daily")).to_be_visible()

    page.click('aside a[href="#notifications"]')
    expect(page.locator("#app")).to_contain_text("Notification preferences")

    page.click('aside a[href="#billing"]')
    expect(page.locator("#app")).to_contain_text("Free")
    expect(page.locator("#app")).to_contain_text("Paid checkout requires Razorpay or Cashfree credentials")

    assert page.locator('aside a[href="#admin"]').count() == 0
    page.click('aside a[href="#support"]')
    page.fill('#tkt-form [name="subject"]', "Onboarding question")
    page.fill('#tkt-form [name="message"]', "Need help verifying domain.")
    page.click('#tkt-form button')
    expect(page.locator("#app")).to_contain_text("Onboarding question")

    # Verify sticky sidebar retains scrollTop when switching bottom sidebar links on shorter viewports
    page.set_viewport_size({"width": 1280, "height": 680})
    settings_link = page.locator('aside a[href="#settings"]')
    settings_link.scroll_into_view_if_needed()
    before_scroll = page.evaluate("document.querySelector('aside').scrollTop")
    assert before_scroll > 0
    settings_link.click()
    expect(page.locator("#app")).to_contain_text("Save changes")
    after_scroll = page.evaluate("document.querySelector('aside').scrollTop")
    assert after_scroll == before_scroll, f"Sidebar scroll jumped: {before_scroll} -> {after_scroll}"
    page.click("aside .brand")
    expect(page.locator("#app")).to_contain_text("Welcome, Vikram")
    assert page.url.endswith("/#overview")
    page.set_viewport_size({"width": 1380, "height": 900})

    # 6. Independent Super Admin portal rejects customer cookies and redirects to /admin/login
    page.goto(settings.origin + "/admin/")
    page.wait_for_url(settings.origin + "/admin/login")
    expect(page.locator("#login-form")).to_contain_text("Administrator sign in")

    # Mobile responsive check on customer workspace
    page.goto(settings.origin + "/#overview")
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    # 7. Registration Email OTP UI verification
    from backend.app import auth as auth_mod
    captured_otp = []
    orig_smtp = auth_mod._send_smtp
    orig_host, orig_from = settings.smtp_host, settings.smtp_from
    settings.smtp_host = "smtp.gmail.com"
    settings.smtp_from = "sender@example.org"
    auth_mod._send_smtp = lambda to, subj, body: captured_otp.append(
        body.splitlines()[0].rsplit(":", 1)[-1].strip()
    )
    otp_uid = None
    try:
        otp_email = uuid4().hex + "@example.org"
        otp_page = browser.new_page(viewport={"width": 1280, "height": 800})
        otp_page.on("pageerror", lambda e: errors.append(str(e)))
        otp_page.goto(settings.origin + "/#register")
        otp_page.fill("[name=name]", "OTP User")
        otp_page.fill("[name=email]", otp_email)
        otp_page.fill("[name=password]", secrets.token_urlsafe(22))
        otp_page.click("form button")
        expect(otp_page.locator("#app")).to_contain_text("Verify your email")
        assert len(captured_otp) == 1 and len(captured_otp[0]) == 6
        otp_page.fill("[name=otp]", captured_otp[0])
        otp_page.click("#otp-form button")
        otp_page.wait_for_selector(".banner")
        me_otp = otp_page.request.get(settings.origin + "/api/v1/auth/me").json()
        assert me_otp["verified"] is True
        otp_uid = me_otp["id"]
        otp_page.close()
    finally:
        auth_mod._send_smtp = orig_smtp
        settings.smtp_host, settings.smtp_from = orig_host, orig_from
        if otp_uid:
            with Session.begin() as db:
                db.execute(delete(Audit).filter_by(actor=otp_uid))
                db.execute(delete(User).filter_by(id=otp_uid))

    # 8. Pure PlatformAdmin logs into /admin/login and explores independent /admin/ console
    sa_email = uuid4().hex + "@example.org"
    sa_pwd = secrets.token_urlsafe(22)
    sa_id = None
    try:
        from backend.app.admin_auth import ph
        from backend.app.admin_models import AdminAuditLog, AdminSession, PlatformAdmin
        with Session.begin() as db:
            pa = PlatformAdmin(
                name="Site Admin QA",
                email=sa_email,
                password_hash=ph.hash(sa_pwd),
                role="owner",
                active=True,
            )
            db.add(pa)
            db.flush()
            sa_id = pa.id
        sa_page = browser.new_page(viewport={"width": 1280, "height": 800})
        sa_page.on("pageerror", lambda e: errors.append(str(e)))
        sa_page.goto(settings.origin + "/admin/login")
        sa_page.fill("#admin-email", sa_email)
        sa_page.fill("#admin-password", sa_pwd)
        sa_page.click("#login-btn")
        sa_page.wait_for_url(settings.origin + "/admin/")
        expect(sa_page.locator(".rp-sidebar")).to_contain_text("Platform Admin")
        expect(sa_page.locator(".rp-sidebar")).to_contain_text("System Health")
        assert "New business" not in sa_page.locator(".rp-sidebar").inner_text()
        expect(sa_page.locator("#rp-body")).to_contain_text("Plan distribution")
        sa_page.click('.rp-sidebar a[href="#tickets"]')
        expect(sa_page.locator("#rp-body")).to_contain_text("Global Ticket Queue")
        expect(sa_page.locator("#rp-body")).to_contain_text("Onboarding question")
        sa_page.click('.rp-sidebar a[href="#health"]')
        expect(sa_page.locator("#rp-body")).to_contain_text("Database")
        sa_page.click('.rp-sidebar a[href="#settings"]')
        expect(sa_page.locator("#rp-body")).to_contain_text("Platform-Wide Configuration")
        sa_page.click("#admin-logout")
        sa_page.wait_for_url(settings.origin + "/admin/login")
        sa_page.close()
    finally:
        if sa_id:
            with Session.begin() as db:
                db.execute(delete(AdminAuditLog).filter_by(admin_id=sa_id))
                db.execute(delete(AdminSession).filter_by(admin_id=sa_id))
                db.execute(delete(PlatformAdmin).filter_by(id=sa_id))

    assert not errors, f"Browser page errors: {errors}"
    print("Phase 12 browser verification passed with 0 page errors")


if __name__ == "__main__":
    service = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=8129, log_level="warning")
    )
    thread = threading.Thread(target=service.run, daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if service.started:
                break
            time.sleep(0.05)
        assert service.started
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            try:
                run_browser(browser)
            finally:
                browser.close()
    finally:
        service.should_exit = True
        thread.join(10)
        with Session.begin() as db:
            if uid:
                db.execute(delete(Audit).filter_by(actor=uid))
            for enquiry in db.scalars(select(Enquiry).filter_by(email=email)):
                db.execute(delete(Audit).filter_by(action="public.contact:" + enquiry.id))
                db.delete(enquiry)
            db.execute(delete(Business).filter_by(name=biz_name))
            if uid:
                db.execute(delete(User).filter_by(id=uid))
        print("Phase 12 QA records cleaned up")
