"""Readiness checks for local staging. Does not send email or use paid providers."""

import json
import hashlib
import time
from concurrent.futures import ThreadPoolExecutor
import httpx
import psutil
from sqlalchemy import create_engine, text
from stage import BASE, CONFIG, ORIGIN, QDRANT, STATE, ZIP


def run():
    assert (BASE / "release.txt").read_text() == hashlib.sha256(
        ZIP.read_bytes()
    ).hexdigest()
    cfg = json.loads(CONFIG.read_text())
    assert cfg["ORIGIN"] == ORIGIN and cfg["QDRANT_URL"] == QDRANT
    db = create_engine(cfg["DATABASE_URL"], hide_parameters=True)
    assert db.url.host == "127.0.0.1" and db.url.database.startswith("rpstage")
    with db.connect() as conn:
        print(
            "Staging migration",
            conn.scalar(text("select version_num from alembic_version")),
        )
    for name, pid in json.loads(STATE.read_text()).items():
        proc = psutil.Process(pid)
        assert proc.is_running() and proc.cwd().lower().startswith(
            str(BASE).lower()
        ), name
    with httpx.Client(base_url=ORIGIN, trust_env=False, timeout=10) as c:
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
        started = time.monotonic()
        with ThreadPoolExecutor(5) as pool:
            assert all(
                r.json() == {"database": "ready"}
                for r in pool.map(c.get, ["/api/v1/health"] * 25)
            )
        print(
            "25 health requests with 5 concurrent clients passed in",
            round(time.monotonic() - started, 2),
            "seconds",
        )
        assert c.get("/api/v1/auth/me").status_code == 401
        assert c.post("/api/v1/billing/webhook", json={}).status_code == 403
        for channel in ["instagram", "whatsapp"]:
            assert (
                c.get(
                    "/webhooks/" + channel,
                    params={
                        "hub.mode": "subscribe",
                        "hub.challenge": "qa",
                        "hub.verify_token": "unconfigured",
                    },
                ).status_code
                == 403
            )
        assert c.get(QDRANT + "/collections").status_code in (401, 403)
        assert (
            c.get(
                QDRANT + "/collections", headers={"api-key": cfg["QDRANT_API_KEY"]}
            ).status_code
            == 200
        )
    print(
        "API, worker process, database, Qdrant authentication and callback rejection checks passed"
    )


if __name__ == "__main__":
    run()
