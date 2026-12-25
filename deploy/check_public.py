"""Chrome end-to-end test across a live ngrok tunnel with disposable staging data."""

import json
import secrets
import httpx
import pymupdf
from playwright.sync_api import sync_playwright, expect
from sqlalchemy import create_engine, text
from stage import CONFIG, ORIGIN
from tunnel import API, PUBLIC, UPSTREAM


def check(page, origin, account):
    page.set_default_timeout(30000)
    page.goto(origin + "/#login", wait_until="domcontentloaded")
    warning = page.get_by_role("button", name="Visit Site")
    login = page.locator('[name=email], header a[href="#login"]')
    warning.or_(login).first.wait_for()
    if warning.is_visible():
        warning.click()
        print("Accepted ngrok first-visit notice")
    login.first.wait_for()
    if (
        not page.locator("[name=email]").is_visible()
        and page.locator('header a[href="#login"]').is_visible()
    ):
        page.click('header a[href="#login"]')
    page.fill("[name=email]", account["email"])
    page.fill("[name=password]", account["password"])
    page.click("form button")
    page.click('.banner a[href="#new"]')
    page.fill("[name=name]", "Public staging QA")
    page.click("form button")
    expect(page.locator(".banner")).to_contain_text("Public staging QA")
    page.click('aside a[href="#inbox"]')
    expect(page.locator("#live")).to_contain_text("Live", timeout=20000)
    print("Public Chrome sign-in, workspace and real-time inbox passed")
    page.click('aside a[href="#knowledge"]')
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text(
            (40, 60),
            "The Indigo travel bag costs INR 749. Its warranty lasts 18 months.",
        )
        page.set_input_files(
            "input[type=file]",
            dict(
                name="staging-check.pdf",
                mimeType="application/pdf",
                buffer=pdf.tobytes(),
            ),
        )
    page.click("form button")
    expect(page.locator("#sources .pill")).to_have_text("Indexed", timeout=250000)
    sid = page.locator("#sources article").get_attribute("data-id")
    print("Public PDF upload and worker indexing passed")
    page.click('aside a[href="#playground"]')
    page.fill("[name=question]", "How much does the Indigo travel bag cost?")
    with page.expect_response(
        lambda r: "/api/v1/ai/test?" in r.url, timeout=560000
    ) as response:
        page.click("form button")
    assert response.value.ok, response.value.status
    answer = response.value.json()
    assert answer["outcome"] == "answered" and "749" in answer["answer"]
    assert answer["references"][0]["source_id"] == sid
    expect(page.locator("#turns")).to_contain_text("749")
    print("Live Gemini answer and source citation verified", answer["answer"])
    page.set_viewport_size(dict(width=390, height=844))
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size(dict(width=1380, height=850))
    page.click('aside a[href="#knowledge"]')
    page.once("dialog", lambda d: d.accept())
    page.click("#sources .danger")
    expect(page.locator("#sources")).to_contain_text("No sources yet", timeout=30000)
    print("Mobile layout and knowledge deletion passed")


def run():
    origin = PUBLIC.read_text().strip()
    endpoints = httpx.get(API, trust_env=False).json()["tunnels"]
    assert origin.startswith("https://") and any(
        t["public_url"] == origin and t["config"]["addr"].rstrip("/") == UPSTREAM
        for t in endpoints
    )
    db = create_engine(
        json.loads(CONFIG.read_text())["DATABASE_URL"], hide_parameters=True
    )
    assert db.url.host == "127.0.0.1" and db.url.database.startswith("rpstage")
    errors = []
    account = dict(
        email=secrets.token_hex(16) + "@example.org",
        password=secrets.token_urlsafe(24),
        name="Public staging test",
    )
    with httpx.Client(
        base_url=ORIGIN + "/api/v1/",
        headers={"x-replypilot": "1", "origin": ORIGIN},
        trust_env=False,
        timeout=30,
    ) as local:
        r = local.post("auth/register", json=account)
        assert r.status_code == 201
        uid = r.json()["id"]
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(channel="chrome", headless=True)
                try:
                    page = browser.new_page()
                    page.on(
                        "pageerror", lambda error: errors.append(type(error).__name__)
                    )
                    check(page, origin, account)
                    assert not errors, errors
                finally:
                    browser.close()
        finally:
            for b in local.get("businesses").raise_for_status().json():
                params = dict(business_id=b["id"])
                for item in (
                    local.get("knowledge/sources", params=params)
                    .raise_for_status()
                    .json()
                ):
                    local.delete(
                        "knowledge/sources/" + item["id"], params=params
                    ).raise_for_status()
            with db.begin() as conn:
                assert (
                    conn.scalar(
                        text("SELECT email FROM users WHERE id=:uid"), dict(uid=uid)
                    )
                    == account["email"]
                )
                conn.execute(
                    text("DELETE FROM audit_logs WHERE actor=:uid"), dict(uid=uid)
                )
                conn.execute(
                    text(
                        "DELETE b FROM businesses b JOIN business_members m ON m.business_id=b.id WHERE m.user_id=:uid AND m.role='owner'"
                    ),
                    dict(uid=uid),
                )
                conn.execute(text("DELETE FROM users WHERE id=:uid"), dict(uid=uid))
            print("Disposable public test records removed")


if __name__ == "__main__":
    run()
