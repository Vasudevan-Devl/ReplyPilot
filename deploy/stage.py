"""Build a clean release and run it on loopback, separate from development."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
import zipfile

from cryptography.fernet import Fernet
from dotenv import dotenv_values
import httpx
import pymysql
import psutil

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / ".local" / "staging"
CONFIG = BASE / "private.json"
STATE = BASE / "running.json"
ZIP = BASE / "replypilot.zip"
INTEGRATIONS = BASE / "integrations.env"
ORIGIN = "http://localhost:8140"
QDRANT = "http://127.0.0.1:6340"
PYTHON = sys.executable


def files():
    for name in [
        "alembic.ini",
        "backend/requirements.txt",
        "backend/Dockerfile",
        "docker-compose.yml",
        ".dockerignore",
        ".env.example",
        "docs/DEPLOYMENT.md",
    ]:
        yield ROOT / name
    for folder, allowed in [
        ("backend/app", {".py"}),
        ("backend/migrations", {".py", ".mako"}),
        ("frontend", {".js", ".css", ".html", ".woff2"}),
    ]:
        for p in sorted((ROOT / folder).rglob("*")):
            if p.is_file() and p.suffix in allowed and not p.name.startswith("."):
                if not p.resolve().is_relative_to(ROOT / folder):
                    raise ValueError("Unexpected link in release")
                yield p


def package():
    BASE.mkdir(exist_ok=True, parents=True)
    with zipfile.ZipFile(ZIP, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for path in files():
            z.write(path, path.relative_to(ROOT).as_posix())
    digest = hashlib.sha256(ZIP.read_bytes()).hexdigest()
    release = BASE / digest[:16]
    with zipfile.ZipFile(ZIP) as z:
        assert z.testzip() is None
        assert not any(Path(p).name == ".env" for p in z.namelist())
        for config_path in [ROOT / ".env", ROOT / "backend/.env", INTEGRATIONS]:
            if config_path.exists():
                for key, value in dotenv_values(config_path).items():
                    if (
                        value
                        and len(value) > 12
                        and any(
                            t in key for t in ("KEY", "SECRET", "PASSWORD", "TOKEN")
                        )
                    ):
                        if any(value.encode() in z.read(m) for m in z.namelist()):
                            raise RuntimeError(
                                "Credential found in package. Do not distribute."
                            )
        z.extractall(release)
        print("Release", digest, len(z.namelist()), "files")
    (BASE / "release.txt").write_text(digest)
    return release


def provision():
    if CONFIG.exists():
        return json.loads(CONFIG.read_text())
    suffix = secrets.token_hex(5)
    name = "rpstage" + suffix
    password = secrets.token_hex(24)
    cfg = dict(
        DATABASE_URL=f"mysql+pymysql://{name}:{password}@127.0.0.1:3306/{name}?charset=utf8mb4",
        SECRET_KEY=secrets.token_urlsafe(48),
        CREDENTIAL_ENCRYPTION_KEY=Fernet.generate_key().decode(),
        QDRANT_API_KEY=secrets.token_urlsafe(32),
        QDRANT_URL=QDRANT,
        ORIGIN=ORIGIN,
    )
    with pymysql.connect(
        host="127.0.0.1", user="root", password=os.getenv("MYSQL_ROOT_PASSWORD", "")
    ) as db:
        with db.cursor() as c:
            c.execute(
                f"CREATE DATABASE {name} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
            c.execute(f"CREATE USER '{name}'@'127.0.0.1' IDENTIFIED BY %s", (password,))
            c.execute(f"GRANT ALL ON {name}.* TO '{name}'@'127.0.0.1'")
    with CONFIG.open("x") as f:
        json.dump(cfg, f)
    print("Created isolated XAMPP staging schema and database account")
    return cfg


def base_env():
    return {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "PATH",
            "SYSTEMROOT",
            "WINDIR",
            "USERPROFILE",
            "TEMP",
            "TMP",
            "APPDATA",
            "LOCALAPPDATA",
            "PROGRAMDATA",
            "COMSPEC",
            "SSL_CERT_FILE",
            "REQUESTS_CA_BUNDLE",
            "SYSTEMDRIVE",
        }
    }


def app_env(cfg):
    source = {
        **dotenv_values(ROOT / ".env"),
        **dotenv_values(ROOT / "backend/.env"),
        **os.environ,
    }
    keys = [
        "GEMINI_API_KEY",
        "EMBEDDING_MODEL",
        "GENERATION_MODEL",
        "RETRIEVAL_THRESHOLD",
    ]
    permitted = {
        "SMTP_HOST",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "SMTP_FROM",
        "META_APP_ID",
        "META_APP_SECRET",
        "META_GRAPH_VERSION",
        "WHATSAPP_VERIFY_TOKEN",
        "INSTAGRAM_VERIFY_TOKEN",
        "WHATSAPP_CONFIG_ID",
        "RAZORPAY_KEY_ID",
        "RAZORPAY_KEY_SECRET",
        "RAZORPAY_WEBHOOK_SECRET",
        "CASHFREE_APP_ID",
        "CASHFREE_SECRET_KEY",
        *keys,
    }
    extra = (
        {k: v for k, v in dotenv_values(INTEGRATIONS, interpolate=False).items() if v}
        if INTEGRATIONS.exists()
        else {}
    )
    if extra.keys() - permitted:
        raise ValueError("Unsupported variable in local staging integration file")
    if extra.get("RAZORPAY_KEY_ID") and not extra["RAZORPAY_KEY_ID"].startswith(
        "rzp_test_"
    ):
        raise ValueError("Use Razorpay test credentials on staging")
    return {
        **base_env(),
        **{k: source[k] for k in keys if source.get(k)},
        **cfg,
        **extra,
        "CASHFREE_ENV": "sandbox",
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


def wait_ready(url, process, headers=None):
    with httpx.Client(trust_env=False, timeout=3) as client:
        for _ in range(80):
            if process.poll() is not None:
                raise RuntimeError(
                    "Service stopped during startup. Check staging logs."
                )
            try:
                if client.get(url, headers=headers).is_success:
                    return
            except httpx.RequestError:
                pass
            time.sleep(0.25)
    raise RuntimeError("Startup deadline exceeded")


def serve():
    for port in [8140, 6340, 6341, 6342]:
        with socket.socket() as s:
            s.bind(("127.0.0.1", port))
    release = package()
    cfg = provision()
    env = app_env(cfg)
    for task in [["upgrade", "head"], ["check"]]:
        subprocess.run(
            [PYTHON, "-m", "alembic", *task], cwd=release, env=env, check=True
        )
    qdir = BASE / "vectors"
    qdir.mkdir(exist_ok=True)
    children = {}

    def start(name, command, cwd=release, variables=env):
        with (BASE / (name + ".log")).open("ab") as out:
            proc = subprocess.Popen(
                command,
                cwd=cwd,
                env=variables,
                stdout=out,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
            )
        children[name] = proc
        return proc

    stop = BASE / "stop"
    stop.unlink(missing_ok=True)
    try:
        q = start(
            "vectors",
            [str(ROOT / ".local/qdrant/qdrant.exe")],
            qdir,
            {
                **base_env(),
                "QDRANT__SERVICE__HOST": "127.0.0.1",
                "QDRANT__SERVICE__HTTP_PORT": "6340",
                "QDRANT__SERVICE__GRPC_PORT": "6341",
                "QDRANT__CLUSTER__P2P__PORT": "6342",
                "QDRANT__TELEMETRY_DISABLED": "true",
                "QDRANT__SERVICE__API_KEY": cfg["QDRANT_API_KEY"],
            },
        )
        wait_ready(QDRANT + "/collections", q, {"api-key": cfg["QDRANT_API_KEY"]})
        api = start(
            "api",
            [
                PYTHON,
                "-m",
                "uvicorn",
                "backend.app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8140",
                "--no-access-log",
            ],
        )
        wait_ready(ORIGIN + "/api/v1/health", api)
        start("worker", [PYTHON, "-u", "-m", "backend.app.worker"])
        STATE.write_text(json.dumps({k: v.pid for k, v in children.items()}))
        print("Ready", ORIGIN, flush=True)
        while not stop.exists():
            for name, p in children.items():
                if p.poll() is not None:
                    raise RuntimeError(name + " exited")
            time.sleep(0.5)
    finally:
        STATE.unlink(missing_ok=True)
        for proc in reversed(list(children.values())):
            if proc.poll() is None:
                # Windows venv launchers have a separate Python child.
                owned = psutil.Process(proc.pid).children(recursive=True)
                for child in owned:
                    try:
                        child.terminate()
                    except psutil.NoSuchProcess:
                        pass
                psutil.wait_procs(owned, timeout=5)
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["package", "serve", "stop"])
    action = parser.parse_args().action
    if action == "serve":
        serve()
    elif action == "package":
        package()
    elif STATE.exists():
        (BASE / "stop").touch()
