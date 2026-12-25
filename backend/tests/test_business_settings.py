from .test_api import a, b, client, creds, signup
from backend.app import rag
from backend.app.models import Business
from sqlalchemy.orm import Session


TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00"
    b"\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def test_business_settings_validation_media_hours_branding_and_isolation(client):
    signup(client)
    bid = client.post(b, json={"name": "Horizon Craft"}).json()["id"]
    url = f"{b}/{bid}"

    # 1. Validation checks
    assert (
        client.put(url, json={"name": "Horizon Craft", "contact_email": "bad-email"}).status_code
        == 422
    )
    assert (
        client.put(url, json={"name": "Horizon Craft", "timezone": "Mars/Olympus"}).status_code
        == 422
    )
    assert (
        client.put(
            url,
            json={
                "name": "Horizon Craft",
                "weekly_hours": {
                    "mon": {"enabled": True, "periods": [{"open": "18:00", "close": "09:00"}]}
                },
            },
        ).status_code
        == 422
    )
    assert (
        client.put(
            url,
            json={
                "name": "Horizon Craft",
                "weekly_hours": {
                    "mon": {
                        "enabled": True,
                        "periods": [
                            {"open": "09:00", "close": "14:00"},
                            {"open": "13:00", "close": "18:00"},
                        ],
                    }
                },
            },
        ).status_code
        == 422
    )

    # 2. Media upload validation & persistence
    bad_up = client.post(
        f"{url}/media/logo", files={"file": ("evil.svg", b"<svg>alert(1)</svg>", "image/svg+xml")}
    )
    assert bad_up.status_code == 422

    ok_up = client.post(
        f"{url}/media/logo", files={"file": ("logo.png", TINY_PNG, "image/png")}
    )
    assert ok_up.status_code == 200
    logo_url = ok_up.json()["url"]
    assert logo_url.startswith(f"/api/v1/businesses/{bid}/media/logo")
    fetched = client.get(logo_url)
    assert fetched.status_code == 200 and fetched.content == TINY_PNG

    # 3. Full update (general, weekly split hours, holidays, colors, privacy)
    full_payload = {
        "name": "Horizon Craft Co",
        "industry": "E-commerce Store",
        "website": "https://horizoncraft.example",
        "logo": logo_url,
        "contact_email": "hello@horizoncraft.example",
        "contact_phone": "+91 98765 00112",
        "address": "42 Anna Salai, Chennai",
        "country": "India",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "description": "Handcrafted Indian home goods.",
        "primary_color": "#5b21b6",
        "secondary_color": "#0891b2",
        "weekly_hours": {
            "mon": {
                "enabled": True,
                "periods": [
                    {"open": "09:00", "close": "13:00"},
                    {"open": "14:00", "close": "19:00"},
                ],
            },
            "tue": {"enabled": True, "periods": [{"open": "09:00", "close": "18:00"}]},
            "wed": {"enabled": True, "periods": [{"open": "09:00", "close": "18:00"}]},
            "thu": {"enabled": True, "periods": [{"open": "09:00", "close": "18:00"}]},
            "fri": {"enabled": True, "periods": [{"open": "09:00", "close": "18:00"}]},
            "sat": {"enabled": False, "periods": []},
            "sun": {"enabled": False, "periods": []},
        },
        "holidays": [{"date": "2027-01-26", "label": "Republic Day"}],
        "privacy_settings": {
            "retention_days": 180,
            "ai_logging_enabled": False,
            "anonymize_exports": True,
            "show_ai_disclosure": True,
        },
    }
    saved = client.put(url, json=full_payload)
    assert saved.status_code == 200
    reloaded = client.get(url).json()
    assert reloaded["name"] == "Horizon Craft Co"
    assert reloaded["currency"] == "INR"
    assert len(reloaded["weekly_hours"]["mon"]["periods"]) == 2
    assert reloaded["holidays"][0]["label"] == "Republic Day"
    assert reloaded["privacy_settings"]["retention_days"] == 180
    assert reloaded["primary_color"] == "#5b21b6"

    # 4. AI Personality speaking styles + avatar + Notification matrix
    ai_res = client.put(
        "/api/v1/ai/assistant",
        params={"business_id": bid},
        json={
            "name": "Mira",
            "tone": "Professional-friendly",
            "speaking_perspective": "first_person_singular",
            "identity_type": "personal_portfolio",
        },
    )
    assert ai_res.status_code == 200
    with Session(client.db) as db:
        persona = rag.resolve_persona(db, bid, rag.Preferences.model_validate(ai_res.json()))
        assert persona["speaking_voice"] == "first_person_singular"

    notif_res = client.put(
        "/api/v1/notifications/preferences",
        json={
            "new_conversation": True,
            "unanswered_question": True,
            "handoff_requested": True,
            "new_lead": True,
            "agent_reply": False,
            "system_alerts": True,
            "channels": {
                "new_conversation": {"in_app": True, "email": True},
                "unanswered_question": {"in_app": True, "email": False},
                "handoff_requested": {"in_app": True, "email": True},
                "new_lead": {"in_app": True, "email": False},
                "agent_reply": {"in_app": False, "email": False},
                "system_alerts": {"in_app": True, "email": True},
            },
        },
    )
    assert notif_res.status_code == 200
    assert notif_res.json()["channels"]["agent_reply"]["in_app"] is False
    assert notif_res.json()["channels"]["new_conversation"]["email"] is True

    # 5. Tenant B isolation: cannot read, edit, or upload to Tenant A's business settings
    client.post(a + "register", json={**creds, "email": "other-settings@example.org"})
    assert client.get(url).status_code == 404
    assert client.put(url, json={"name": "Hijack"}).status_code == 404
    assert (
        client.post(
            f"{url}/media/logo", files={"file": ("x.png", TINY_PNG, "image/png")}
        ).status_code
        == 404
    )
