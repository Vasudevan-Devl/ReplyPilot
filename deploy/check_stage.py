"""Chrome smoke test of the packaged staging server and its independent worker."""

from pathlib import Path
import json
import secrets
import sys
import threading
import httpx
import pymupdf
from playwright.sync_api import sync_playwright, expect
from sqlalchemy import create_engine, text
from stage import CONFIG, ROOT, ORIGIN, QDRANT

sys.path.insert(0, str(ROOT))
from examples.store.site import server

site = "http://localhost:8126"
api = ORIGIN + "/api/v1/"
errors = []


def new_page(browser):
    page = browser.new_page()
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.set_default_timeout(15000)
    return page


def signup(browser, email, label):
    p = new_page(browser)
    p.goto(ORIGIN + "/#register")
    pw = secrets.token_urlsafe(24)
    p.fill("[name=name]", label)
    for attempt in range(2):
        p.fill("[name=email]", email)
        p.fill("[name=password]", pw)
        p.click("form button")
        p.locator('.banner a[href="#new"]').wait_for()
        if not attempt:
            p.click("#logout")
    p.click('.banner a[href="#new"]')
    p.fill("[name=name]", label)
    p.click("form button")
    expect(p.locator(".banner")).to_contain_text(label)
    return p, p.input_value("#switch")


def check(browser, emails):
    people = [
        signup(browser, email, "Staging " + letter)
        for email, letter in zip(emails, "AB")
    ]
    for i, (p, bid) in enumerate(people):
        foreign = people[1 - i][1]
        assert p.locator("#switch option").count() == 2
        p.click('aside a[href="#team"]')
        expect(p.locator("#body")).to_contain_text(emails[i])
        assert emails[1 - i] not in p.inner_text("body")
        for url in [
            "businesses/" + foreign + "/members",
            "knowledge/sources?business_id=" + foreign,
            "conversations?business_id=" + foreign,
            "billing/subscription?business_id=" + foreign,
        ]:
            assert p.request.get(api + url).status == 404
        assert p.request.get(api + "admin/enquiries").status == 403
    print("Registration, immediate login, workspace and team isolation passed")
    p, bid = people[0]
    p.click('aside a[href="#knowledge"]')
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text(
            (40, 60),
            "The Indigo travel bag costs INR 749. Its warranty lasts 18 months.",
        )
        file = {
            "name": "staging.pdf",
            "mimeType": "application/pdf",
            "buffer": pdf.tobytes(),
        }
    p.set_input_files("input[type=file]", file)
    p.click("form button")
    expect(p.locator("#sources .pill")).to_have_text("Indexed", timeout=250000)
    sid = p.locator("#sources article").get_attribute("data-id")
    assert (
        "INR 749"
        in p.request.get(api + f"knowledge/sources/{sid}?business_id={bid}").json()[
            "preview"
        ]
    )
    print("Real PDF upload, background extraction and verified vector indexing passed")
    p.click('aside a[href="#assistant"]')
    p.check("input[name=enabled]")
    p.click("form button")
    expect(p.locator("#notice")).to_contain_text("Assistant settings saved")
    p.click('aside a[href="#website"]')
    p.fill("[name=origins]", site)
    p.fill("[name=title]", "Staging support")
    p.check("[name=enabled]")
    p.click("form button")
    snippet = p.input_value("textarea[readonly]")
    assert ORIGIN + "/widget.js" in snippet
    p.click('aside a[href="#inbox"]')
    expect(p.locator("#live")).to_contain_text("Live")
    with server(snippet) as shop:
        thread = threading.Thread(target=shop.serve_forever, daemon=True)
        thread.start()
        try:
            v = new_page(browser)
            v.set_viewport_size(dict(width=390, height=844))
            v.goto(site)
            v.click("#open")
            v.fill("input[aria-label=Message]", "How much is the Indigo travel bag?")
            with v.expect_response(
                lambda r: "/api/v1/chat/message?" in r.url
                and r.request.method == "POST",
                timeout=550000,
            ) as resp:
                v.click('button[aria-label="Send message"]')
            assert resp.value.ok, resp.value.status
            result = resp.value.json()["messages"][-1]
            assert result["sender"] == "assistant" and "749" in result["text"]
            expect(p.locator("#chats button")).to_have_count(1, timeout=10000)
            p.click("#chats button")
            expect(p.locator(".messages")).to_contain_text("749")
            print(
                "Mobile cross-origin widget, Gemini answer and WebSocket inbox passed"
            )
        finally:
            shop.shutdown()
            thread.join(5)
    p.click('aside a[href="#knowledge"]')
    p.once("dialog", lambda d: d.accept())
    p.click("#sources .danger")
    expect(p.locator("#sources")).to_contain_text("No sources yet", timeout=30000)
    assert not errors, errors


def run():
    cfg = json.loads(CONFIG.read_text())
    db = create_engine(cfg["DATABASE_URL"], hide_parameters=True)
    assert db.url.host == "127.0.0.1" and db.url.database.startswith("rpstage")
    assert cfg["ORIGIN"] == ORIGIN and cfg["QDRANT_URL"] == QDRANT
    emails = [secrets.token_hex(12) + "@example.org" for _ in range(2)]
    with httpx.Client(base_url=ORIGIN, trust_env=False) as c:
        for route in [
            "/",
            "/admin/",
            "/widget.js",
            "/api/v1/health",
            "/api/v1/billing/plans",
        ]:
            r = c.get(route)
            assert (
                r.status_code == 200
                and r.headers["x-content-type-options"] == "nosniff"
            )
        assert c.get("/api/v1/auth/me").status_code == 401
        assert c.post("/api/v1/auth/login", json={}).status_code == 403
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            try:
                check(browser, emails)
            finally:
                browser.close()
    finally:
        with db.begin() as conn:
            for email in emails:
                uid = conn.scalar(
                    text("SELECT id FROM users WHERE email=:e"), dict(e=email)
                )
                if not uid:
                    continue
                for bid in conn.scalars(
                    text(
                        "SELECT business_id FROM business_members WHERE user_id=:u AND role='owner'"
                    ),
                    dict(u=uid),
                ).all():
                    if conn.scalar(
                        text(
                            "SELECT count(*) FROM knowledge_sources WHERE business_id=:b"
                        ),
                        dict(b=bid),
                    ):
                        print(
                            "Incomplete run, preserving staging records for diagnosis"
                        )
                        continue
                    conn.execute(
                        text("DELETE FROM audit_logs WHERE business_id=:b"), dict(b=bid)
                    )
                    conn.execute(
                        text("DELETE FROM businesses WHERE id=:b"), dict(b=bid)
                    )
                if not conn.scalar(
                    text("SELECT count(*) FROM business_members WHERE user_id=:u"),
                    dict(u=uid),
                ):
                    conn.execute(
                        text("DELETE FROM audit_logs WHERE actor=:u"), dict(u=uid)
                    )
                    conn.execute(text("DELETE FROM users WHERE id=:u"), dict(u=uid))
    print("Source removed, staging test users cleaned up, no browser errors")


if __name__ == "__main__":
    run()
