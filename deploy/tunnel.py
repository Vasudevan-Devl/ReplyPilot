"""Expose a staging-only HTTPS entry point via the installed ngrok agent."""

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import time
import threading
from urllib.parse import urlsplit

from dotenv import dotenv_values
import httpx
import uvicorn
from stage import BASE, CONFIG, ORIGIN, STATE, app_env

TOKEN_FILE = BASE / "ngrok.env"
AGENT_CONFIG = BASE / "agent.yml"
PUBLIC = BASE / "public-url.txt"
STOP = BASE / "stop-tunnel"
UPSTREAM = "http://127.0.0.1:8142"
API = "http://127.0.0.1:4042/api/tunnels"


def read_token():
    token = dotenv_values(TOKEN_FILE, encoding="utf-8-sig", interpolate=False).get(
        "NGROK_AUTHTOKEN"
    )
    if not token or not token.strip():
        raise SystemExit("Save NGROK_AUTHTOKEN in .local/staging/ngrok.env first.")
    if any(c.isspace() for c in token):
        raise SystemExit("Paste only the token, without the ngrok command.")
    return token


def agent_url(proc):
    with httpx.Client(trust_env=False, timeout=2) as client:
        for _ in range(90):
            if proc.poll() is not None:
                break
            try:
                response = client.get(API)
                tunnels = response.json()["tunnels"] if response.is_success else []
                for item in tunnels:
                    address = item.get("config", {}).get("addr", "")
                    origin = item.get("public_url", "")
                    if address.rstrip("/") == UPSTREAM and re.fullmatch(
                        r"https://[a-zA-Z0-9.-]+", origin
                    ):
                        return origin
            except (httpx.HTTPError, KeyError, ValueError):
                pass
            time.sleep(0.5)
    raise RuntimeError("ngrok did not announce a matching HTTPS endpoint.")


def public_app(origin):
    from fastapi.responses import JSONResponse
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    from backend.app.main import app
    from backend.app.config import settings

    if settings.origin != origin:
        raise RuntimeError("Incorrect public origin.")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[urlsplit(origin).hostname])

    @app.middleware("http")
    async def staging_guard(request, call_next):
        path = request.url.path.rstrip("/").lower()
        if path in {"/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect"}:
            return JSONResponse({"detail": "Unavailable on public staging."}, 404)
        if path == "/api/v1/auth/register":
            return JSONResponse(
                {
                    "detail": "Create a staging account on localhost:8140, then sign in here."
                },
                403,
            )
        response = await call_next(request)
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response

    return app


def run():
    if not STATE.exists():
        raise SystemExit("Start local staging first.")
    with httpx.Client(trust_env=False, timeout=5) as client:
        client.get(ORIGIN + "/api/v1/health").raise_for_status()
    release_id = (BASE / "release.txt").read_text().strip()
    if not re.fullmatch("[a-f0-9]{64}", release_id):
        raise SystemExit("Invalid staging release.")
    release = BASE / release_id[:16]
    if not (release / "backend/app/main.py").is_file():
        raise SystemExit("Missing staging application.")
    cfg = json.loads(CONFIG.read_text())
    if cfg["ORIGIN"] != ORIGIN or "/rpstage" not in cfg["DATABASE_URL"]:
        raise SystemExit("Staging configuration required.")
    for port in (4042, 8142):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    exe = shutil.which("ngrok")
    if not exe:
        raise SystemExit("Install the ngrok agent first.")
    AGENT_CONFIG.write_text('version: "3"\nagent:\n  web_addr: 127.0.0.1:4042\n')
    token = read_token()
    env = app_env(cfg)
    STOP.unlink(missing_ok=True)
    PUBLIC.unlink(missing_ok=True)
    proc = subprocess.Popen(
        [
            exe,
            "http",
            UPSTREAM,
            "--config",
            str(AGENT_CONFIG),
            "--inspect=false",
            "--log=stdout",
            "--log-format=json",
        ],
        env={**os.environ, "NGROK_AUTHTOKEN": token},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )

    def sanitized_errors():
        for line in proc.stdout:
            for code in set(re.findall(rb"ERR_NGROK_[0-9]+", line)):
                print("ngrok:", code.decode(), flush=True)

    threading.Thread(target=sanitized_errors, daemon=True).start()
    try:
        origin = agent_url(proc)
        os.chdir(release)
        sys.path.insert(0, str(release))
        os.environ.clear()
        os.environ.update(env, ORIGIN=origin)
        server = uvicorn.Server(
            uvicorn.Config(
                public_app(origin),
                host="127.0.0.1",
                port=8142,
                access_log=False,
                proxy_headers=False,
                log_level="warning",
            )
        )

        def monitor():
            while proc.poll() is None and STATE.exists() and not STOP.exists():
                if server.started and not PUBLIC.exists():
                    PUBLIC.write_text(origin)
                    print("Ready", origin, flush=True)
                time.sleep(0.5)
            server.should_exit = True

        threading.Thread(target=monitor, daemon=True).start()
        server.run()
    finally:
        PUBLIC.unlink(missing_ok=True)
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["serve", "stop"])
    if parser.parse_args().action == "serve":
        run()
    else:
        STOP.touch()
