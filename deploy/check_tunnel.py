"""Run the staging host checks locally or across an active ngrok tunnel."""

import argparse
import json
import os
import secrets
import sys
import httpx
from sqlalchemy import create_engine, text
from stage import BASE, CONFIG, ORIGIN, app_env
from tunnel import PUBLIC, public_app


def check(client, origin, credentials):
    assert client.get("/api/v1/health").json() == {"database": "ready"}
    assert client.get("/widget.js").is_success
    assert client.get("/openapi.json").status_code == 404
    assert client.post("/api/v1/auth/register", json={}).status_code == 403
    assert client.get("/api/v1/auth/me").status_code == 401
    login = client.post("/api/v1/auth/login", json=credentials)
    assert login.status_code == 200, login.status_code
    cookies = login.headers.get_list("set-cookie")
    assert len(cookies) == 2 and all(
        "secure" in c.lower() and "httponly" in c.lower() for c in cookies
    )
    result = client.post("/api/v1/businesses", json={"name": "Tunnel QA"})
    assert result.status_code == 201, result.status_code
    bid = result.json()["id"]
    channels = client.get("/api/v1/channels", params={"business_id": bid}).json()
    for kind in ("whatsapp", "instagram"):
        assert channels[kind]["webhook_url"] == origin + "/webhooks/" + kind
    print(
        "Health, staging access policy, login, secure cookies and callback URLs passed"
    )
    if hasattr(client, "websocket_connect"):
        with client.websocket_connect(
            origin.replace("https://", "wss://") + "/api/v1/events",
            headers={"origin": origin},
        ) as ws:
            ws.send_json({"business_id": bid})
            assert ws.receive_json()["event"] == "ready"
    else:
        from websockets.sync.client import connect

        with connect(
            origin.replace("https://", "wss://") + "/api/v1/events",
            origin=origin,
            additional_headers={
                "Cookie": "; ".join(k + "=" + v for k, v in client.cookies.items())
            },
            open_timeout=12,
        ) as ws:
            ws.send(json.dumps({"business_id": bid}))
            assert json.loads(ws.recv(timeout=10))["event"] == "ready"
    assert client.post("/api/v1/auth/logout").is_success
    print("Authenticated WebSocket and logout passed")


def run(live):
    cfg = json.loads(CONFIG.read_text())
    db = create_engine(cfg["DATABASE_URL"], hide_parameters=True)
    assert db.url.host == "127.0.0.1" and db.url.database.startswith("rpstage")
    if live:
        from tunnel import API, UPSTREAM

        origin = PUBLIC.read_text().strip()
        endpoints = httpx.get(API, trust_env=False).json()["tunnels"]
        assert origin.startswith("https://") and any(
            t["public_url"] == origin and t["config"]["addr"].rstrip("/") == UPSTREAM
            for t in endpoints
        )
    else:
        origin = "https://staging.example.invalid"
    headers = {"origin": origin, "x-replypilot": "1", "ngrok-skip-browser-warning": "1"}
    credentials = {
        "email": secrets.token_hex(14) + "@example.org",
        "password": secrets.token_urlsafe(24),
    }
    r = httpx.post(
        ORIGIN + "/api/v1/auth/register",
        json={"name": "Test", **credentials},
        headers={"x-replypilot": "1", "origin": ORIGIN},
        trust_env=False,
    )
    assert r.status_code == 201, r.status_code
    uid = r.json()["id"]
    try:
        if live:
            client = httpx.Client(
                base_url=origin, headers=headers, trust_env=False, timeout=15
            )
        else:
            from fastapi.testclient import TestClient

            release = BASE / (BASE / "release.txt").read_text().strip()[:16]
            env = app_env(cfg)
            os.chdir(release)
            sys.path.insert(0, str(release))
            os.environ.update(env, ORIGIN=origin)
            client = TestClient(public_app(origin), base_url=origin, headers=headers)
        with client:
            check(client, origin, credentials)
    finally:
        with db.begin() as conn:
            assert (
                conn.scalar(text("SELECT email FROM users WHERE id=:uid"), {"uid": uid})
                == credentials["email"]
            )
            conn.execute(text("DELETE FROM audit_logs WHERE actor=:uid"), {"uid": uid})
            conn.execute(
                text(
                    "DELETE b FROM businesses b JOIN business_members m ON m.business_id=b.id WHERE m.user_id=:uid AND m.role='owner'"
                ),
                {"uid": uid},
            )
            conn.execute(text("DELETE FROM users WHERE id=:uid"), {"uid": uid})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    run(parser.parse_args().live)
