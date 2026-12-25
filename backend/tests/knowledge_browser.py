"""Opt-in Chrome + MariaDB test. Commits only its generated tenants, then removes them."""

import os, sys, io, secrets, subprocess, time, threading
from backend.app import worker
from backend.app.config import settings

settings.qdrant_url = settings.gemini_api_key = settings.smtp_host = ""
if len(sys.argv) > 1:
    mode, bid = sys.argv[1:]
    if mode == "crash":
        original = worker.process

        def interrupt(db, source):
            original(db, source)
            db.flush()
            os._exit(37)

        worker.process = interrupt
    if mode == "failure":

        def unavailable(url):
            raise TimeoutError("Injected network outage")

        worker.crawl = unavailable
    while worker.run_once(bid) or mode == "failure":
        if mode == "failure":
            with worker.Session() as db:
                row = db.scalar(
                    worker.select(worker.Source).filter_by(
                        business_id=bid, kind="website"
                    )
                )
                if row and row.status == "Failed":
                    break
            time.sleep(0.4)
    sys.exit(0)

import pymupdf, uvicorn
from docx import Document
from sqlalchemy import select, delete, func
from playwright.sync_api import sync_playwright, expect
from backend.app.main import app
from backend.app.models import Audit, User, Business
from backend.app.knowledge_models import Source, Chunk
from backend.app.database import Session

origin = settings.origin = "http://127.0.0.1:8124"
created = []


def signup(browser):
    page = browser.new_page()
    page.set_default_timeout(10000)
    email = secrets.token_hex(12) + "@example.org"
    page.goto(origin + "/#register")
    page.fill("[name=name]", "Browser test")
    page.fill("[name=email]", email)
    page.fill("[name=password]", secrets.token_hex(16))
    page.click("form button")
    page.click(".banner a")
    uid = page.request.get(origin + "/api/v1/auth/me").json()["id"]
    page.fill("[name=name]", "Knowledge QA " + email)
    page.click("form button")
    page.wait_for_selector(".banner")
    bid = page.input_value("#switch")
    created.append((uid, bid, email))
    page.click('aside a[href="#knowledge"]')
    expect(page.locator("#sources")).to_contain_text("No sources yet")
    return page, bid


def execute(mode, bid):
    command = ["backend.tests.knowledge_browser", mode, bid]
    if mode == "recover":
        command = ["backend.app.worker", "--business-id", bid, "--drain"]
    result = subprocess.run(
        [sys.executable, "-m", *command],
        env={**os.environ, "QDRANT_URL": "", "GEMINI_API_KEY": ""},
        timeout=65,
    )
    assert result.returncode == (37 if mode == "crash" else 0)


def check(browser):
    page, bid = signup(browser)
    other, oid = signup(browser)

    def upload(name, data):
        page.set_input_files(
            "input[type=file]",
            {"name": name, "mimeType": "application/octet-stream", "buffer": data},
        )
        page.click("form button")

    def row(name):
        return page.locator("#sources article").filter(has_text=name)

    doc = Document()
    doc.add_paragraph("Returns accepted")
    buf = io.BytesIO()
    doc.save(buf)
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((40, 40), "Shipping information")
        files = [
            ("ship.pdf", pdf.tobytes(), "Shipping information"),
            ("returns.docx", buf.getvalue(), "Returns accepted"),
            ("policy.txt", b"Privacy policy", "Privacy policy"),
            ("stock.csv", b"Category,Quantity", "Category | Quantity"),
        ]
    for name, data, preview in files:
        upload(name, data)
        expect(row(name)).to_contain_text("Queued")
    for name, data, error in [
        ("copy.txt", b"Privacy policy", "already exists"),
        ("bad.pdf", b"bad file", "readable PDF"),
        ("oversized.txt", b"a" * 5242881, "exceeds 5 MB"),
    ]:
        upload(name, data)
        expect(page.locator("form [role=alert]")).to_contain_text(error)
    print("PASS four browser uploads, duplicate, invalid and oversized")
    execute("crash", bid)
    with Session() as db:
        assert (
            db.scalar(
                select(func.count()).select_from(Chunk).filter_by(business_id=bid)
            )
            == 0
        )
        assert (
            db.scalar(
                select(func.count())
                .select_from(Source)
                .filter_by(business_id=bid, status="Queued")
            )
            == 4
        )
    execute("recover", bid)
    for name, _, preview in files:
        expect(row(name)).to_contain_text("Embedding pending", timeout=18000)
        row(name).get_by_text("Preview").click()
        expect(page.locator("dialog[open] pre")).to_contain_text(preview)
        page.click("dialog[open] button")
    print(
        "PASS abrupt worker exit, transaction rollback, restart recovery, automatic status and previews"
    )
    item = row("ship.pdf")
    sid = item.get_attribute("data-id")
    api = origin + "/api/v1/knowledge/"
    assert other.request.get(api + "sources?business_id=" + oid).json() == []
    for target in (oid, bid):
        path = api + "sources/" + sid
        for method, extra in [
            ("GET", ""),
            ("POST", "/retry"),
            ("POST", "/reprocess"),
            ("DELETE", ""),
        ]:
            assert (
                other.request.fetch(
                    path + extra + "?business_id=" + target,
                    method=method,
                    headers={"x-replypilot": "1"},
                ).status
                == 404
            )
    for action, payload in [
        ("manual", {"title": "Bad", "content": "bad"}),
        ("website", {"url": "https://example.com/"}),
    ]:
        assert (
            other.request.post(
                api + action + "?business_id=" + bid,
                data=payload,
                headers={"x-replypilot": "1"},
            ).status
            == 404
        )
    assert (
        other.request.post(
            api + "upload?business_id=" + bid,
            multipart={
                "file": {
                    "name": "other.txt",
                    "mimeType": "text/plain",
                    "buffer": b"bad",
                }
            },
            headers={"x-replypilot": "1"},
        ).status
        == 404
    )
    other.click("#reload")
    expect(other.locator("#sources")).to_contain_text("No sources yet")
    print(
        "PASS tenant isolation for listing, detail, submission, retry, reprocess and deletion"
    )
    item.get_by_text("Reprocess").click()
    expect(item).to_contain_text("Queued")
    execute("recover", bid)
    expect(item).to_contain_text("Embedding pending", timeout=18000)
    with Session() as db:
        assert (
            db.scalar(select(func.count()).select_from(Chunk).filter_by(source_id=sid))
            == 1
        )
    page.once("dialog", lambda d: d.accept())
    item.get_by_text("Delete", exact=True).click()
    expect(item).to_have_count(0)
    with Session() as db:
        assert (
            db.scalar(select(func.count()).select_from(Chunk).filter_by(source_id=sid))
            == 0
        )
    print("PASS reprocess and chunk deletion")
    page.select_option("#kind", "website")
    page.fill("[name=url]", "https://example.com/")
    page.click("form button")
    site = row("https://example.com/")
    expect(site).to_contain_text("Queued")
    execute("failure", bid)
    expect(site).to_contain_text("Attempt 3 of 3", timeout=16000)
    site.get_by_text("Retry", exact=True).click()
    expect(site).to_contain_text("Queued")
    execute("recover", bid)
    expect(site).to_contain_text("Embedding pending", timeout=18000)
    site.get_by_text("Preview").click()
    expect(page.locator("dialog[open] pre")).to_contain_text("Example Domain")
    page.click("dialog[open] button")
    print(
        "PASS website submission, three timeouts, terminal failure, manual retry and real public crawl"
    )
    page.screenshot(path=".local/sources.png", full_page=True)


server = uvicorn.Server(
    uvicorn.Config(app, host="127.0.0.1", port=8124, log_level="warning")
)
thread = threading.Thread(target=server.run, daemon=True)
thread.start()
try:
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    assert server.started
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        check(browser)
        browser.close()
finally:
    server.should_exit = True
    thread.join(5)
    with Session.begin() as db:
        for uid, bid, email in created:
            assert (
                db.get(User, uid).email == email
                and db.get(Business, bid).name == "Knowledge QA " + email
            )
            db.execute(delete(Audit).filter_by(actor=uid))
            db.execute(delete(Business).filter_by(id=bid))
            db.execute(delete(User).filter_by(id=uid))
    print("Cleaned up test tenants:", len(created))
