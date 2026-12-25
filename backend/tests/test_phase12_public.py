from .test_api import client


def test_public_pages_headers_and_contact_form(client):
    for route in ("/", "/admin/", "/widget.js", "/openapi.json", "/api/v1/health"):
        res = client.get(route)
        assert res.status_code == 200
        assert res.headers.get("x-content-type-options") == "nosniff"
        assert res.headers.get("x-frame-options") == "DENY"
        assert res.headers.get("referrer-policy") == "no-referrer"
        if route.startswith("/api/"):
            assert res.headers.get("cache-control") == "no-store"

    # Public pricing returns seeded plans without authentication
    plans = client.get("/api/v1/billing/plans")
    assert plans.status_code == 200 and len(plans.json()) >= 4

    # Public contact form validates and accepts enquiries
    bad = client.post(
        "/api/v1/public/contact",
        json={"name": "A", "email": "not-an-email", "message": "Hi"},
    )
    assert bad.status_code == 422

    ok = client.post(
        "/api/v1/public/contact",
        json={
            "name": "Priya Menon",
            "email": "priya@example.org",
            "company": "Indigo Craft",
            "message": "Interested in Business plan onboarding.",
        },
    )
    assert ok.status_code == 201 and ok.json()["ok"] is True
