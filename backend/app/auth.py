import secrets, hashlib, smtplib, ssl, jwt, httpx
from email.message import EmailMessage
from datetime import timedelta
from fastapi import (
    APIRouter,
    Request,
    Response,
    HTTPException,
    Depends,
    BackgroundTasks,
)
from pydantic import BaseModel, EmailStr, Field, ConfigDict
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select, delete
from sqlalchemy.exc import IntegrityError
from .config import settings as cfg
from .database import database, Session
from .models import User, Refresh, Reset, Verify, Audit, Member, now

router = APIRouter(prefix="/auth")
dbdep = Depends(database)
ph = PasswordHasher()
dummy = ph.hash(secrets.token_hex())


class Email(BaseModel):
    email: EmailStr


class Credentials(Email):
    password: str = Field(max_length=256)


class Register(Credentials):
    name: str = Field(min_length=1, max_length=100, pattern=r"\S")
    password: str = Field(min_length=10, max_length=256)


class Code(BaseModel):
    token: str = Field(max_length=128)


class OtpCode(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    otp: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class NewPassword(Code):
    password: str = Field(min_length=10, max_length=256)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def fail():
    raise HTTPException(401, "Please sign in again.")


def current(request: Request, db: Session = dbdep):
    try:
        claims = jwt.decode(
            request.cookies.get("access", ""),
            cfg.secret_key,
            algorithms=["HS256"],
            options={"require": ["exp", "sid", "sub"]},
        )
    except jwt.InvalidTokenError:
        fail()
    session = db.get(Refresh, claims["sid"])
    if not session or session.user_id != claims["sub"] or session.expires <= now():
        fail()
    user = db.get(User, session.user_id)
    if not user or not user.active:
        fail()
    return user


auth = Depends(current)


def public(u):
    return dict(
        name=u.name,
        email=u.email,
        id=u.id,
        verified=u.verified,
        email_configured=bool(
            (cfg.brevo_api_key and cfg.smtp_from) or (cfg.smtp_host and cfg.smtp_from)
        ),
    )


def issue(db, u, response):
    raw = secrets.token_urlsafe(48)
    session = Refresh(
        user_id=u.id, digest=digest(raw), expires=now() + timedelta(days=14)
    )
    db.add(session)
    db.flush()
    access = jwt.encode(
        dict(sub=u.id, sid=session.id, exp=int(__import__("time").time()) + 900),
        cfg.secret_key,
        algorithm="HS256",
    )
    db.commit()
    for key, value, age in [("access", access, 900), ("refresh", raw, 1209600)]:
        response.set_cookie(
            key,
            value,
            max_age=age,
            httponly=True,
            samesite="lax",
            secure=cfg.origin.startswith("https://"),
        )
    return public(u)


@router.post("/register", status_code=201)
def register(data: Register, response: Response, db: Session = dbdep):
    u = User(
        name=data.name.strip(),
        email=data.email.lower(),
        password_hash=ph.hash(data.password),
    )
    db.add(u)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "Email already registered.")
    db.add(Audit(actor=u.id, action="registered"))
    return issue(db, u, response)


@router.post("/login")
def login(data: Credentials, response: Response, db: Session = dbdep):
    u = db.scalar(select(User).filter_by(email=data.email.lower()))
    try:
        ph.verify(u.password_hash if u else dummy, data.password)
    except VerifyMismatchError:
        raise HTTPException(401, "Incorrect email or password.")
    if not u or not u.active:
        fail()
    db.add(Audit(actor=u.id, action="login"))
    return issue(db, u, response)


def lookup(db, model, token):
    return db.scalar(select(model).filter_by(digest=digest(token)).with_for_update())


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Session = dbdep):
    row = lookup(db, Refresh, request.cookies.get("refresh", ""))
    if not row or row.expires <= now():
        fail()
    u = db.get(User, row.user_id)
    if not u.active:
        fail()
    db.delete(row)
    return issue(db, u, response)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = dbdep):
    row = lookup(db, Refresh, request.cookies.get("refresh", ""))
    if row:
        db.delete(row)
    db.commit()
    for key in ["access", "refresh"]:
        response.delete_cookie(key)
    return {"ok": True}


@router.get("/me")
def me(u: User = auth):
    return public(u)


class ProfileEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=100, pattern=r"\S")


@router.put("/me")
def update_me(data: ProfileEdit, u: User = auth, db: Session = dbdep):
    u.name = data.name
    db.add(Audit(actor=u.id, action="account.updated"))
    db.commit()
    return public(u)


@router.post("/deactivate")
def deactivate(response: Response, u: User = auth, db: Session = dbdep):
    u.active = False
    db.execute(delete(Refresh).filter_by(user_id=u.id))
    db.add(Audit(actor=u.id, action="account.deactivated"))
    db.commit()
    for key in ["access", "refresh"]:
        response.delete_cookie(key)
    return {"ok": True}


@router.delete("/me")
def delete_account(response: Response, u: User = auth, db: Session = dbdep):
    u.active = False
    u.name = "Deleted User"
    u.email = f"deleted-{u.id}@deleted.invalid"
    db.execute(delete(Refresh).filter_by(user_id=u.id))
    db.add(Audit(actor=u.id, action="account.deleted"))
    db.commit()
    for key in ["access", "refresh"]:
        response.delete_cookie(key)
    return {"ok": True}


def _send_smtp(to_email: str, subject: str, body: str):
    if cfg.brevo_api_key and cfg.smtp_from:
        try:
            r = httpx.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={
                    "api-key": cfg.brevo_api_key,
                    "content-type": "application/json",
                },
                json={
                    "sender": {"email": cfg.smtp_from, "name": "ReplyPilot"},
                    "to": [{"email": to_email}],
                    "subject": subject,
                    "textContent": body,
                },
                timeout=10,
            )
            if r.status_code >= 400:
                raise HTTPException(502, "Email delivery failed.")
            return
        except httpx.HTTPError:
            raise HTTPException(502, "Email delivery failed.")
    if not cfg.smtp_host or not cfg.smtp_from:
        raise HTTPException(503, "Email delivery requires SMTP configuration.")
    msg = EmailMessage()
    msg["From"] = cfg.smtp_from
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(cfg.smtp_host, 587, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if cfg.smtp_user:
                smtp.login(cfg.smtp_user, cfg.smtp_password)
            smtp.send_message(msg)
    except OSError:
        raise HTTPException(502, "Email delivery failed.")


def mail(db, u, model, route):
    if not (
        (cfg.brevo_api_key and cfg.smtp_from) or (cfg.smtp_host and cfg.smtp_from)
    ):
        raise HTTPException(503, "Email delivery requires SMTP configuration.")
    if u:
        raw = secrets.token_urlsafe(32)
        db.add(
            model(
                user_id=u.id, digest=digest(raw), expires=now() + timedelta(minutes=30)
            )
        )
        _send_smtp(
            u.email,
            "ReplyPilot • " + route.replace("-", " "),
            f"Open this link within 30 minutes. Ignore it if you did not request it.\n{cfg.origin}/#{route}/{raw}",
        )
        db.commit()
    return {"ok": True}


@router.post("/send-otp")
def send_otp(u: User = auth, db: Session = dbdep):
    if u.verified:
        return {"ok": True, "already_verified": True}
    otp = f"{secrets.randbelow(1000000):06d}"
    db.execute(delete(Verify).filter_by(user_id=u.id))
    db.add(
        Verify(
            user_id=u.id,
            digest=digest(f"otp:{u.id}:{otp}"),
            expires=now() + timedelta(minutes=10),
        )
    )
    _send_smtp(
        u.email,
        "ReplyPilot • Your verification OTP",
        f"Your 6-digit ReplyPilot verification code is: {otp}\n\nThis code expires in 10 minutes. Ignore this email if you did not create an account.",
    )
    db.commit()
    return {"ok": True, "email": u.email}


@router.post("/verify-otp")
def verify_otp(data: OtpCode, u: User = auth, db: Session = dbdep):
    row = db.scalar(
        select(Verify)
        .filter_by(user_id=u.id, digest=digest(f"otp:{u.id}:{data.otp}"))
        .with_for_update()
    )
    if not row or row.expires <= now():
        raise HTTPException(400, "Invalid or expired OTP code.")
    u.verified = True
    db.execute(delete(Verify).filter_by(user_id=u.id))
    db.add(Audit(actor=u.id, action="account.verified_otp"))
    db.commit()
    return public(u)


@router.post("/forgot-password")
def forgot(data: Email, db: Session = dbdep):
    return mail(
        db,
        db.scalar(select(User).filter_by(email=data.email.lower(), active=True)),
        Reset,
        "reset-password",
    )


@router.post("/request-verification")
def request_verification(u: User = auth, db: Session = dbdep):
    return mail(db, u, Verify, "verify-email")


def consume(db, model, data):
    row = lookup(db, model, data.token)
    if not row or row.expires <= now():
        raise HTTPException(400, "Invalid or expired link.")
    u = db.get(User, row.user_id)
    db.execute(delete(model).filter_by(user_id=u.id))
    return u


@router.post("/reset-password")
def reset(data: NewPassword, db: Session = dbdep):
    u = consume(db, Reset, data)
    u.password_hash = ph.hash(data.password)
    db.execute(delete(Refresh).filter_by(user_id=u.id))
    db.commit()
    return {"ok": True}


@router.post("/verify-email")
def verify(data: Code, db: Session = dbdep):
    u = consume(db, Verify, data)
    u.verified = True
    db.commit()
    return {"ok": True}
