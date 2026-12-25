"""Independent Platform Super Admin authentication, session management, TOTP MFA, and audit helper."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from datetime import timedelta
from urllib.parse import quote

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import desc, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as OrmSession

from .admin_models import AdminAuditLog, AdminSession, PlatformAdmin
from .config import settings
from .crypto import decrypt_secret, encrypt_secret
from .database import Session, database
from .models import now

dbdep = Depends(database)

router = APIRouter(prefix="/admin", tags=["Platform Admin Auth"])
ph = PasswordHasher()
_DUMMY_HASH = ph.hash("replypilot-admin-dummy-constant-time")

ADMIN_ACCESS_COOKIE = "rp_admin_access"
ADMIN_REFRESH_COOKIE = "rp_admin_refresh"
ADMIN_AUD = "replypilot-admin"
ADMIN_MFA_AUD = "replypilot-admin-mfa"
ADMIN_MFA_SETUP_AUD = "replypilot-admin-mfa-setup"
ACCESS_TTL_SECONDS = 3600
REFRESH_TTL_SECONDS = 43200  # 12 hours
ADMIN_ROLES = {"owner", "admin", "support"}


def _digest(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def client_ip(request: Request | None) -> str | None:
    if not request or not request.client:
        return None
    return request.client.host


def admin_public(admin: PlatformAdmin) -> dict:
    return {
        "id": admin.id,
        "name": admin.name,
        "email": admin.email,
        "role": admin.role,
        "active": bool(admin.active),
        "mfa_enabled": bool(admin.mfa_enabled),
        "last_login_at": admin.last_login_at.isoformat() if admin.last_login_at else None,
        "created_at": admin.created_at.isoformat() if admin.created_at else None,
    }


def record_audit(
    db: OrmSession,
    action: str,
    *,
    admin: PlatformAdmin | None = None,
    actor_email: str | None = None,
    target_type: str = "platform",
    target_id: str | None = None,
    details: dict | None = None,
    ip_address: str | None = None,
) -> AdminAuditLog:
    entry = AdminAuditLog(
        admin_id=admin.id if admin else None,
        actor_email=actor_email or (admin.email if admin else "system"),
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details or {},
        ip_address=ip_address,
    )
    db.add(entry)
    return entry


# --- RFC 6238 TOTP Helpers (SHA1, 6 digits, 30s period) ---


def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _totp_at(secret_b32: str, counter: int) -> str:
    padded = secret_b32.strip().upper().replace(" ", "")
    padded += "=" * ((8 - len(padded) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    msg = struct.pack(">Q", counter)
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return f"{code_int % 1_000_000:06d}"


def verify_totp(secret_b32: str, code: str, window: int = 1) -> bool:
    clean = (code or "").strip()
    if len(clean) != 6 or not clean.isdigit():
        return False
    counter = int(time.time() // 30)
    for drift in range(-window, window + 1):
        if hmac.compare_digest(_totp_at(secret_b32, counter + drift), clean):
            return True
    return False


def provisioning_uri(email: str, secret_b32: str, issuer: str = "ReplyPilot Admin") -> str:
    label = f"{quote(issuer)}:{quote(email)}"
    return (
        f"otpauth://totp/{label}?secret={secret_b32}"
        f"&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"
    )


def _fail_admin_auth() -> None:
    raise HTTPException(401, "Admin authentication required.")


def admin_current(request: Request, db: OrmSession = dbdep) -> PlatformAdmin:
    token = request.cookies.get(ADMIN_ACCESS_COOKIE, "")
    if not token:
        _fail_admin_auth()
    try:
        claims = jwt.decode(
            token,
            settings.secret_key,
            algorithms=["HS256"],
            audience=ADMIN_AUD,
            options={"require": ["exp", "sid", "sub", "aud"]},
        )
    except jwt.InvalidTokenError:
        _fail_admin_auth()
    session = db.get(AdminSession, claims["sid"])
    if (
        not session
        or session.admin_id != claims["sub"]
        or session.revoked
        or session.expires_at <= now()
    ):
        _fail_admin_auth()
    admin = db.get(PlatformAdmin, session.admin_id)
    if not admin or not admin.active:
        _fail_admin_auth()
    return admin


require_admin = Depends(admin_current)


def admin_owner_current(admin: PlatformAdmin = require_admin) -> PlatformAdmin:
    if admin.role != "owner":
        raise HTTPException(403, "Platform owner permissions required.")
    return admin


require_owner_admin = Depends(admin_owner_current)


def _set_admin_cookies(response: Response, access_jwt: str, raw_refresh: str) -> None:
    secure = settings.origin.startswith("https://")
    for key, val, age in (
        (ADMIN_ACCESS_COOKIE, access_jwt, ACCESS_TTL_SECONDS),
        (ADMIN_REFRESH_COOKIE, raw_refresh, REFRESH_TTL_SECONDS),
    ):
        response.set_cookie(
            key,
            val,
            max_age=age,
            httponly=True,
            samesite="lax",
            secure=secure,
            path="/",
        )


def _clear_admin_cookies(response: Response) -> None:
    for key in (ADMIN_ACCESS_COOKIE, ADMIN_REFRESH_COOKIE):
        response.delete_cookie(key, path="/")


def _issue_session(
    db: OrmSession,
    admin: PlatformAdmin,
    response: Response,
    request: Request | None,
    *,
    mfa_verified: bool = False,
) -> dict:
    raw_refresh = secrets.token_urlsafe(48)
    session = AdminSession(
        admin_id=admin.id,
        token_hash=_digest(raw_refresh),
        expires_at=now() + timedelta(seconds=REFRESH_TTL_SECONDS),
        revoked=False,
        ip_address=client_ip(request),
        user_agent=(request.headers.get("user-agent", "")[:255] if request else None),
    )
    db.add(session)
    admin.last_login_at = now()
    db.flush()
    access_jwt = jwt.encode(
        {
            "sub": admin.id,
            "sid": session.id,
            "aud": ADMIN_AUD,
            "role": admin.role,
            "exp": int(time.time()) + ACCESS_TTL_SECONDS,
        },
        settings.secret_key,
        algorithm="HS256",
    )
    record_audit(
        db,
        "admin.login",
        admin=admin,
        target_type="platform_admin",
        target_id=admin.id,
        details={"session_id": session.id, "mfa_verified": mfa_verified},
        ip_address=client_ip(request),
    )
    db.commit()
    _set_admin_cookies(response, access_jwt, raw_refresh)
    return {"mfa_required": False, "admin": admin_public(admin)}


# --- Request Schemas ---


class AdminLoginBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, max_length=12)


class AdminMfaVerifyBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    mfa_token: str = Field(min_length=10, max_length=2048)
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class AdminMfaEnableBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    setup_token: str = Field(min_length=10, max_length=2048)
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    password: str = Field(min_length=1, max_length=256)


class AdminMfaDisableBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")
    password: str = Field(min_length=1, max_length=256)


class CreateAdminBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=120, pattern=r"\S")
    email: EmailStr
    password: str = Field(min_length=12, max_length=256)
    role: str = Field(default="admin", pattern=r"^(owner|admin|support)$")


class UpdateAdminBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    role: str | None = Field(default=None, pattern=r"^(owner|admin|support)$")
    active: bool | None = None


# --- Endpoints ---


@router.post("/auth/login")
def admin_login(
    data: AdminLoginBody,
    request: Request,
    response: Response,
    db: OrmSession = dbdep,
):
    email = data.email.lower()
    admin = db.scalar(select(PlatformAdmin).filter_by(email=email))
    try:
        ph.verify(admin.password_hash if admin else _DUMMY_HASH, data.password)
    except VerifyMismatchError:
        record_audit(
            db,
            "admin.login_failed",
            actor_email=email,
            target_type="platform_admin",
            target_id=admin.id if admin else None,
            details={"reason": "invalid_credentials"},
            ip_address=client_ip(request),
        )
        db.commit()
        raise HTTPException(401, "Incorrect email or password.")
    if not admin:
        raise HTTPException(401, "Incorrect email or password.")
    if not admin.active:
        record_audit(
            db,
            "admin.login_blocked",
            admin=admin,
            target_type="platform_admin",
            target_id=admin.id,
            details={"reason": "inactive"},
            ip_address=client_ip(request),
        )
        db.commit()
        raise HTTPException(403, "Platform admin account is disabled.")

    if admin.mfa_enabled and admin.mfa_secret_encrypted:
        if not data.totp_code:
            mfa_token = jwt.encode(
                {
                    "sub": admin.id,
                    "aud": ADMIN_MFA_AUD,
                    "exp": int(time.time()) + 300,
                },
                settings.secret_key,
                algorithm="HS256",
            )
            return {"mfa_required": True, "mfa_token": mfa_token}
        secret = decrypt_secret(admin.mfa_secret_encrypted)
        if not verify_totp(secret, data.totp_code):
            record_audit(
                db,
                "admin.mfa_failed",
                admin=admin,
                target_type="platform_admin",
                target_id=admin.id,
                ip_address=client_ip(request),
            )
            db.commit()
            raise HTTPException(401, "Invalid authenticator code.")
        return _issue_session(db, admin, response, request, mfa_verified=True)

    return _issue_session(db, admin, response, request, mfa_verified=False)


@router.post("/auth/mfa/verify")
def admin_mfa_verify(
    data: AdminMfaVerifyBody,
    request: Request,
    response: Response,
    db: OrmSession = dbdep,
):
    try:
        claims = jwt.decode(
            data.mfa_token,
            settings.secret_key,
            algorithms=["HS256"],
            audience=ADMIN_MFA_AUD,
            options={"require": ["exp", "sub", "aud"]},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401, "MFA challenge expired. Sign in again.")
    admin = db.get(PlatformAdmin, claims["sub"])
    if not admin or not admin.active or not admin.mfa_enabled or not admin.mfa_secret_encrypted:
        raise HTTPException(401, "MFA challenge invalid.")
    secret = decrypt_secret(admin.mfa_secret_encrypted)
    if not verify_totp(secret, data.code):
        record_audit(
            db,
            "admin.mfa_failed",
            admin=admin,
            target_type="platform_admin",
            target_id=admin.id,
            ip_address=client_ip(request),
        )
        db.commit()
        raise HTTPException(401, "Invalid authenticator code.")
    return _issue_session(db, admin, response, request, mfa_verified=True)


@router.post("/auth/refresh")
def admin_refresh(request: Request, response: Response, db: OrmSession = dbdep):
    raw = request.cookies.get(ADMIN_REFRESH_COOKIE, "")
    if not raw:
        _fail_admin_auth()
    session = db.scalar(select(AdminSession).filter_by(token_hash=_digest(raw)))
    if not session or session.revoked or session.expires_at <= now():
        _fail_admin_auth()
    admin = db.get(PlatformAdmin, session.admin_id)
    if not admin or not admin.active:
        _fail_admin_auth()
    new_raw = secrets.token_urlsafe(48)
    session.token_hash = _digest(new_raw)
    session.expires_at = now() + timedelta(seconds=REFRESH_TTL_SECONDS)
    access_jwt = jwt.encode(
        {
            "sub": admin.id,
            "sid": session.id,
            "aud": ADMIN_AUD,
            "role": admin.role,
            "exp": int(time.time()) + ACCESS_TTL_SECONDS,
        },
        settings.secret_key,
        algorithm="HS256",
    )
    db.commit()
    _set_admin_cookies(response, access_jwt, new_raw)
    return {"admin": admin_public(admin)}


@router.post("/auth/logout")
def admin_logout(request: Request, response: Response, db: OrmSession = dbdep):
    session = None
    admin = None
    token = request.cookies.get(ADMIN_ACCESS_COOKIE, "")
    if token:
        try:
            claims = jwt.decode(
                token,
                settings.secret_key,
                algorithms=["HS256"],
                audience=ADMIN_AUD,
                options={"verify_exp": False, "require": ["sid", "sub", "aud"]},
            )
            session = db.get(AdminSession, claims["sid"])
            if session and session.admin_id == claims["sub"]:
                admin = db.get(PlatformAdmin, session.admin_id)
        except jwt.InvalidTokenError:
            session = None
    if session is None:
        raw = request.cookies.get(ADMIN_REFRESH_COOKIE, "")
        if raw:
            session = db.scalar(select(AdminSession).filter_by(token_hash=_digest(raw)))
            if session:
                admin = db.get(PlatformAdmin, session.admin_id)
    if session:
        session.revoked = True
        record_audit(
            db,
            "admin.logout",
            admin=admin,
            target_type="platform_admin",
            target_id=admin.id if admin else None,
            details={"session_id": session.id},
            ip_address=client_ip(request),
        )
        db.commit()
    _clear_admin_cookies(response)
    return {"ok": True}


@router.get("/auth/me")
def admin_me(admin: PlatformAdmin = require_admin):
    return {"admin": admin_public(admin)}


@router.post("/auth/mfa/setup")
def admin_mfa_setup(admin: PlatformAdmin = require_admin):
    secret = generate_totp_secret()
    setup_token = jwt.encode(
        {
            "sub": admin.id,
            "aud": ADMIN_MFA_SETUP_AUD,
            "sec": encrypt_secret(secret),
            "exp": int(time.time()) + 600,
        },
        settings.secret_key,
        algorithm="HS256",
    )
    return {
        "secret": secret,
        "otpauth_uri": provisioning_uri(admin.email, secret),
        "setup_token": setup_token,
    }


@router.post("/auth/mfa/enable")
def admin_mfa_enable(
    data: AdminMfaEnableBody,
    request: Request,
    admin: PlatformAdmin = require_admin,
    db: OrmSession = dbdep,
):
    try:
        ph.verify(admin.password_hash, data.password)
    except VerifyMismatchError:
        raise HTTPException(401, "Incorrect password.")
    try:
        claims = jwt.decode(
            data.setup_token,
            settings.secret_key,
            algorithms=["HS256"],
            audience=ADMIN_MFA_SETUP_AUD,
            options={"require": ["exp", "sub", "sec", "aud"]},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(400, "MFA setup expired. Generate a new key.")
    if claims["sub"] != admin.id:
        raise HTTPException(403, "MFA setup token belongs to another admin.")
    secret = decrypt_secret(claims["sec"])
    if not verify_totp(secret, data.code):
        raise HTTPException(400, "Verification code does not match.")
    admin.mfa_secret_encrypted = encrypt_secret(secret)
    admin.mfa_enabled = True
    record_audit(
        db,
        "admin.mfa_enabled",
        admin=admin,
        target_type="platform_admin",
        target_id=admin.id,
        ip_address=client_ip(request),
    )
    db.commit()
    return {"admin": admin_public(admin)}


@router.post("/auth/mfa/disable")
def admin_mfa_disable(
    data: AdminMfaDisableBody,
    request: Request,
    admin: PlatformAdmin = require_admin,
    db: OrmSession = dbdep,
):
    try:
        ph.verify(admin.password_hash, data.password)
    except VerifyMismatchError:
        raise HTTPException(401, "Incorrect password.")
    if not admin.mfa_enabled or not admin.mfa_secret_encrypted:
        raise HTTPException(400, "MFA is not enabled.")
    secret = decrypt_secret(admin.mfa_secret_encrypted)
    if not verify_totp(secret, data.code):
        raise HTTPException(400, "Invalid authenticator code.")
    admin.mfa_enabled = False
    admin.mfa_secret_encrypted = None
    record_audit(
        db,
        "admin.mfa_disabled",
        admin=admin,
        target_type="platform_admin",
        target_id=admin.id,
        ip_address=client_ip(request),
    )
    db.commit()
    return {"admin": admin_public(admin)}


@router.get("/auth/sessions")
def admin_sessions(admin: PlatformAdmin = require_admin, db: OrmSession = dbdep):
    rows = db.scalars(
        select(AdminSession)
        .filter_by(admin_id=admin.id)
        .order_by(desc(AdminSession.created_at))
        .limit(20)
    ).all()
    return [
        {
            "id": s.id,
            "ip_address": s.ip_address,
            "user_agent": s.user_agent,
            "revoked": bool(s.revoked),
            "expires_at": s.expires_at.isoformat(),
            "created_at": s.created_at.isoformat(),
        }
        for s in rows
    ]


@router.post("/auth/sessions/{session_id}/revoke")
def admin_revoke_session(
    session_id: str,
    request: Request,
    admin: PlatformAdmin = require_admin,
    db: OrmSession = dbdep,
):
    session = db.get(AdminSession, session_id)
    if not session or session.admin_id != admin.id:
        raise HTTPException(404, "Session not found.")
    session.revoked = True
    record_audit(
        db,
        "admin.session_revoked",
        admin=admin,
        target_type="admin_session",
        target_id=session.id,
        ip_address=client_ip(request),
    )
    db.commit()
    return {"ok": True}


@router.get("/admins")
def list_platform_admins(
    admin: PlatformAdmin = require_admin,
    db: OrmSession = dbdep,
):
    rows = db.scalars(select(PlatformAdmin).order_by(PlatformAdmin.created_at)).all()
    return [admin_public(row) for row in rows]


@router.post("/admins", status_code=201)
def create_platform_admin(
    data: CreateAdminBody,
    request: Request,
    actor: PlatformAdmin = require_owner_admin,
    db: OrmSession = dbdep,
):
    email = data.email.lower()
    new_admin = PlatformAdmin(
        name=data.name.strip(),
        email=email,
        password_hash=ph.hash(data.password),
        role=data.role,
        active=True,
    )
    db.add(new_admin)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A platform admin with this email already exists.")
    record_audit(
        db,
        "platform_admin.created",
        admin=actor,
        target_type="platform_admin",
        target_id=new_admin.id,
        details={"email": email, "role": data.role},
        ip_address=client_ip(request),
    )
    db.commit()
    return admin_public(new_admin)


@router.patch("/admins/{admin_id}")
def update_platform_admin(
    admin_id: str,
    data: UpdateAdminBody,
    request: Request,
    actor: PlatformAdmin = require_owner_admin,
    db: OrmSession = dbdep,
):
    target = db.get(PlatformAdmin, admin_id)
    if not target:
        raise HTTPException(404, "Platform admin not found.")
    if target.id == actor.id and data.active is False:
        raise HTTPException(400, "Cannot deactivate your own active session.")
    if (
        (data.active is False or (data.role is not None and data.role != "owner"))
        and target.role == "owner"
        and target.active
    ):
        other_owners = db.scalars(
            select(PlatformAdmin).filter(
                PlatformAdmin.role == "owner",
                PlatformAdmin.active.is_(True),
                PlatformAdmin.id != target.id,
            )
        ).all()
        if not other_owners:
            raise HTTPException(400, "At least one active platform owner must remain.")
    if data.role is not None:
        target.role = data.role
    if data.active is not None:
        target.active = data.active
        if not data.active:
            for s in db.scalars(select(AdminSession).filter_by(admin_id=target.id, revoked=False)).all():
                s.revoked = True
    record_audit(
        db,
        "platform_admin.updated",
        admin=actor,
        target_type="platform_admin",
        target_id=target.id,
        details={"role": target.role, "active": bool(target.active)},
        ip_address=client_ip(request),
    )
    db.commit()
    return admin_public(target)
