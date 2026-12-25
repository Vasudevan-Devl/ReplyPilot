import time, logging, mimetypes
from collections import defaultdict, deque

mimetypes.add_type("model/gltf-binary", ".glb")
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from sqlalchemy import text
from . import auth, businesses, knowledge, ai, widget,inbox,realtime,channels,crm,analytics,notifications,billing,admin,admin_auth
from .config import settings
from .database import Session

app = FastAPI(title="ReplyPilot", version="1.0")
requests = defaultdict(deque)


@app.middleware("http")
async def guard(req: Request, call_next):
    if req.url.path in widget.PUBLIC:
        if req.method not in ("POST", "OPTIONS"):
            return JSONResponse({"detail": "POST required."}, 405)
        if req.method == "POST":
            if "content-length" not in req.headers:
                return JSONResponse({"detail": "Length required."}, 411)
            if int(req.headers["content-length"]) > 16384:
                return JSONResponse({"detail": "Request too large."}, 413)
    elif req.method not in ("GET", "HEAD", "OPTIONS") and not req.url.path.startswith("/webhooks/") and req.url.path != "/api/v1/billing/webhook":
        if (
            req.headers.get("x-replypilot") != "1"
            or req.headers.get("origin", settings.origin) != settings.origin
        ):
            return JSONResponse({"detail": "Invalid request origin or header."}, 403)
        is_admin_login = req.url.path in (
            "/api/v1/admin/auth/login",
            "/api/v1/admin/auth/mfa/verify",
        )
        is_admin_auth = req.url.path.startswith("/api/v1/admin/auth/")
        is_otp = req.url.path in ("/api/v1/auth/send-otp", "/api/v1/auth/verify-otp")
        is_user_auth = req.url.path.startswith("/api/v1/auth/")
        bucket_key = (
            req.client.host if req.client else "unknown",
            is_admin_login,
            is_admin_auth,
            is_user_auth,
            is_otp,
        )
        bucket = requests[bucket_key]
        t = time.monotonic()
        while bucket and bucket[0] < t - 60:
            bucket.popleft()
        cap = (
            5
            if is_otp
            else (10 if is_admin_login else (25 if (is_user_auth or is_admin_auth) else 120))
        )
        if len(bucket) >= cap:
            return JSONResponse({"detail": "Try again in one minute."}, 429)
        bucket.append(t)
    try:
        res = await call_next(req)
    except Exception as error:
        logging.error("Request failed %s", type(error).__name__)
        res = JSONResponse({"detail": "Service unavailable."}, 503)
    if req.url.path in widget.PUBLIC and getattr(req.state, "widget_origin", None):
        res.headers["Access-Control-Allow-Origin"] = req.state.widget_origin
        res.headers["Vary"] = "Origin"
    elif req.method in ("GET", "HEAD", "OPTIONS") and req.url.path.startswith(
        ("/assets/robots/", "/vendor/three/", "/vendor/rp-robot3d.js")
    ):
        res.headers["Access-Control-Allow-Origin"] = "*"
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Referrer-Policy"] = "no-referrer"
    res.headers["X-Frame-Options"] = "DENY"
    if req.url.path.startswith("/api/"):
        res.headers["Cache-Control"] = "no-store"
    return res


@app.exception_handler(RequestValidationError)
async def invalid(req, exc):
    error = exc.errors()[0]
    return JSONResponse({"detail": str(error["loc"][-1]) + ": " + error["msg"]}, 422)


@app.get("/api/v1/health")
def health():
    with Session() as db:
        db.execute(text("SELECT id FROM users LIMIT 1"))
    return {"database": "ready"}


@app.get("/admin/login")
def admin_login_page():
    return FileResponse("frontend/admin/login.html")


for module in (auth, businesses, knowledge, ai, widget,inbox,realtime,channels,crm,analytics,notifications,billing,admin_auth,admin):
    app.include_router(module.router, prefix="/api/v1")
app.include_router(channels.webhooks)
app.mount("/", StaticFiles(directory="frontend", html=True))
