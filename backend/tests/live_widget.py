"""Real RAG on an unrelated local HTTP server. Uses the snippet saved by the dashboard."""

from threading import Thread
from playwright.sync_api import expect
from .live_rag import main, upload
from examples.store.site import server
from backend.app.config import settings
from backend.app.database import engine
from backend.app import worker
from backend.app.widget_models import Message
from backend.app.ai_models import Usage
from sqlalchemy import select

site = "http://localhost:8126"


def check(owner, visitor):
    bid, sid = upload(owner, "749")
    owner.click('aside a[href="#assistant"]')
    owner.check("[name=enabled]")
    owner.click("form button")
    expect(owner.locator("#notice")).to_contain_text("Assistant settings saved")
    owner.click('aside a[href="#website"]')
    owner.fill("[name=origins]", site)
    owner.fill("[name=title]", "Indigo support")
    owner.check("[name=enabled]")
    owner.click("form button")
    snippet = owner.locator("textarea[readonly]").input_value()
    assert (
        settings.origin + "/widget.js" in snippet
        and settings.gemini_api_key not in snippet
        and settings.qdrant_api_key not in snippet
    )
    with server(snippet) as store:
        thread = Thread(target=store.serve_forever, daemon=True)
        thread.start()
        try:
            visitor.goto(site)
            visitor.click("#open")
            expect(visitor.locator("[data-replypilot] strong")).to_have_text(
                "Indigo support"
            )
            visitor.fill("#lead-name", "Meera Nair")
            visitor.fill("#lead-phone", "+91 98765 11223")
            visitor.click("#start-chat")
            expect(visitor.locator("[aria-label=Message]")).to_be_visible()

            def ask(question, fact):
                visitor.fill("[aria-label=Message]", question)
                with visitor.expect_response(
                    lambda r: "/api/v1/chat/message?" in r.url
                    and r.request.method == "POST",
                    timeout=600000,
                ) as result:
                    visitor.click('button[aria-label="Send message"]')
                response = result.value
                assert response.ok, response.status
                assert "cookie" not in response.request.all_headers()
                body = response.json()
                assert (
                    "references" not in response.text()
                    and "retrieval" not in response.text()
                )
                reply = body["messages"][-1]
                print(reply["sender"], reply["text"])
                assert reply["sender"] == "assistant" and fact in reply["text"]
                expect(visitor.locator(".msg.assistant").last).to_contain_text(fact)
                with worker.Session() as db:
                    msg = db.get(Message, reply["id"])
                    usage = db.get(Usage, msg.usage_id)
                    assert (
                        usage.business_id == bid and usage.outcome == "website_answered"
                    )
                    print([(u["operation"], u["total_tokens"]) for u in usage.calls])
                    assert {u["operation"] for u in usage.calls} == {
                        "generation",
                        "verification",
                        "embedding",
                    }

            ask("What does the Indigo travel bag cost?", "749")
            ask("How long is its warranty?", "18")
            visitor.get_by_text("Helpful", exact=True).last.click()
            expect(visitor.locator("[aria-pressed=true]")).to_have_count(1)
            visitor.screenshot(path=".local/widget-desktop.png")
            visitor.reload()
            visitor.set_viewport_size(dict(width=390, height=844))
            visitor.click("#open")
            expect(visitor.locator(".msg.assistant").last).to_contain_text("18")
            expect(visitor.locator("[aria-pressed=true]")).to_have_count(1)
            visitor.screenshot(path=".local/widget-phone.png")
            visitor.click("#human")
            visitor.fill("#assist input", "customer@example.org")
            visitor.click("#request")
            expect(visitor.locator("#status")).to_contain_text("support team")
            owner.click('aside a[href="#webchat"]')
            owner.click("#threads button")
            expect(owner.locator(".thread")).to_contain_text("749")
            owner.fill("[name=text]", "Thanks for contacting the Indigo team.")
            owner.click("#chat button")
            expect(visitor.locator(".msg.agent")).to_contain_text(
                "Indigo team", timeout=20000
            )
            print("History, feedback, handoff and manual reply verified")
            with visitor.expect_event(
                "requestfailed", lambda r: "/api/v1/chat/config?" in r.url
            ) as denied:
                visitor.goto("http://127.0.0.1:8126/")
            assert (
                visitor.request.post(
                    denied.value.url,
                    headers={"Origin": "http://127.0.0.1:8126"},
                    data={},
                ).status
                == 403
            )
            print("Alternate website origin denied")
            expect(visitor.locator("[data-replypilot]")).to_have_count(0)
        finally:
            store.shutdown()
            thread.join(5)


if __name__ == "__main__":
    main(check)
