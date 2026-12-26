import re
import time
from datetime import date
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from .auth import auth, dbdep
from .models import Audit, Business, BusinessAsset, Member, User, now

router = APIRouter(prefix="/businesses")

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_LABELS = {
    "mon": "Mon",
    "tue": "Tue",
    "wed": "Wed",
    "thu": "Thu",
    "fri": "Fri",
    "sat": "Sat",
    "sun": "Sun",
}
_TIME_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_MEDIA_PATH_RE = re.compile(r"^/api/v1/businesses/[0-9a-f-]+/media/(logo|avatar)(?:\?v=\d+)?$")
_MAX_ASSET_BYTES = 1_048_576  # 1 MB


def default_weekly_hours() -> dict:
    return {
        d: {
            "enabled": d not in ("sat", "sun"),
            "periods": [{"open": "09:00", "close": "18:00"}] if d not in ("sat", "sun") else [],
        }
        for d in WEEKDAYS
    }


def default_privacy_settings() -> dict:
    return {
        "retention_days": 365,
        "ai_logging_enabled": True,
        "anonymize_exports": False,
        "show_ai_disclosure": True,
    }


def _validate_url_or_media(val: str | None, field_name: str, *, allow_http_local: bool = False) -> str | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    if _MEDIA_PATH_RE.match(s):
        return s
    parts = urlsplit(s)
    if parts.scheme not in ("https", "http") or not parts.netloc or parts.username or parts.password:
        raise ValueError(f"Enter a valid {field_name} URL.")
    if parts.scheme == "http" and not allow_http_local and parts.hostname not in ("localhost", "127.0.0.1"):
        raise ValueError(f"{field_name} URL must use HTTPS.")
    if len(s) > 300:
        raise ValueError(f"{field_name} URL is too long.")
    return s


def _summarize_weekly_hours(wh: dict) -> str:
    open_days = [
        f"{DAY_LABELS[d]} {', '.join(p['open'] + '-' + p['close'] for p in wh[d]['periods'])}"
        for d in WEEKDAYS
        if wh.get(d, {}).get("enabled") and wh[d].get("periods")
    ]
    return "; ".join(open_days[:3]) + ("..." if len(open_days) > 3 else "") if open_days else "Closed"


class WorkPeriod(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    open: str = Field(pattern=_TIME_RE.pattern)
    close: str = Field(pattern=_TIME_RE.pattern)

    @field_validator("close")
    @classmethod
    def check_order(cls, v, info):
        op = info.data.get("open", "")
        if op and v <= op:
            raise ValueError("Closing time must be after opening time.")
        return v


class DaySchedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool = True
    periods: list[WorkPeriod] = Field(default_factory=list, max_length=3)


class HolidayEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    label: str = Field(min_length=1, max_length=80)

    @field_validator("date")
    @classmethod
    def valid_date(cls, v):
        date.fromisoformat(v)
        return v


class PrivacySettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    retention_days: int = Field(default=365, ge=0, le=3650)
    ai_logging_enabled: bool = True
    anonymize_exports: bool = False
    show_ai_disclosure: bool = True


class Profile(BaseModel):
    model_config = ConfigDict(
        extra="forbid", str_strip_whitespace=True, str_max_length=1000
    )
    name: str = Field(min_length=1, max_length=120)
    industry: str = ""
    website: str | None = None
    logo: str | None = None
    avatar: str | None = None
    description: str = ""
    address: str = ""
    contact: str = ""
    contact_email: str = ""
    contact_phone: str = Field(default="", max_length=40)
    country: str = Field(default="India", max_length=80)
    currency: str = Field(default="INR", max_length=10)
    hours: str = ""
    timezone: str = "Asia/Kolkata"
    languages: str = "English, Tamil"
    primary_color: str = Field(default="#6c63ff", pattern=_HEX_RE.pattern)
    secondary_color: str = Field(default="#06b6d4", pattern=_HEX_RE.pattern)
    weekly_hours: dict[str, DaySchedule] | None = None
    holidays: list[HolidayEntry] = Field(default_factory=list, max_length=40)
    privacy_settings: PrivacySettings | None = None

    @field_validator("website")
    @classmethod
    def valid_website(cls, v):
        return _validate_url_or_media(v, "website", allow_http_local=True)

    @field_validator("logo", "avatar")
    @classmethod
    def valid_media(cls, v, info):
        return _validate_url_or_media(v, info.field_name, allow_http_local=True)

    @field_validator("contact_email")
    @classmethod
    def valid_email(cls, v):
        if not v:
            return ""
        if "@" not in v or "." not in v.split("@", 1)[-1] or len(v) > 254:
            raise ValueError("Enter a valid contact email.")
        return v.lower()

    @field_validator("timezone")
    @classmethod
    def valid_tz(cls, v):
        try:
            ZoneInfo(v)
        except ZoneInfoNotFoundError:
            raise ValueError("Select a valid IANA timezone.")
        return v

    @field_validator("weekly_hours")
    @classmethod
    def valid_week(cls, v):
        if v is None:
            return None
        for day in v:
            if day not in WEEKDAYS:
                raise ValueError("Invalid weekday key.")
            periods = sorted(v[day].periods, key=lambda p: p.open)
            for i in range(1, len(periods)):
                if periods[i].open < periods[i - 1].close:
                    raise ValueError(f"Overlapping periods on {DAY_LABELS[day]}.")
        return v


def view(b, m):
    raw = dict(b.profile or {})
    merged = {
        "industry": "",
        "website": None,
        "logo": None,
        "avatar": None,
        "description": "",
        "address": "",
        "contact": "",
        "contact_email": "",
        "contact_phone": "",
        "country": "India",
        "currency": "INR",
        "hours": "",
        "timezone": "Asia/Kolkata",
        "languages": "English, Tamil",
        "primary_color": "#6c63ff",
        "secondary_color": "#06b6d4",
        "weekly_hours": default_weekly_hours(),
        "holidays": [],
        "privacy_settings": default_privacy_settings(),
    } | raw
    return dict(**merged, id=b.id, name=b.name, role=m.role, created_at=b.created_at)


def owned(u):
    return (
        select(Business, Member)
        .join(Member)
        .where(Member.user_id == u.id, Business.deleted_at.is_(None))
    )


def tenant(business_id: str, u: User = auth, db: Session = dbdep):
    row = db.execute(owned(u).where(Business.id == business_id)).first()
    if not row:
        raise HTTPException(404, "Business unavailable.")
    if row[0].suspended_at is not None:
        raise HTTPException(
            403, "This business workspace is suspended. Contact platform support."
        )
    if row[1].role != "owner":
        from .billing import require_feature

        require_feature(db, row[0].id, "team")
    return row


def require(m, *roles):
    if m.role not in roles:
        raise HTTPException(403, "Insufficient permissions.")


def save(db, data: Profile, b: Business, m: Member, action: str):
    existing = dict(b.profile or {})
    dumped = data.model_dump(mode="json", exclude={"name"})
    if data.weekly_hours is None:
        dumped["weekly_hours"] = existing.get("weekly_hours") or default_weekly_hours()
    else:
        wh = {
            d: (
                dumped["weekly_hours"].get(d)
                or {"enabled": False, "periods": []}
            )
            for d in WEEKDAYS
        }
        dumped["weekly_hours"] = wh
        if not dumped.get("hours"):
            dumped["hours"] = _summarize_weekly_hours(wh)
    if data.privacy_settings is None:
        dumped["privacy_settings"] = existing.get("privacy_settings") or default_privacy_settings()
    if not dumped.get("contact") and (dumped.get("contact_email") or dumped.get("contact_phone")):
        dumped["contact"] = " · ".join(
            x for x in (dumped.get("contact_email"), dumped.get("contact_phone")) if x
        )
    b.name = data.name
    b.profile = dumped
    db.add(Audit(actor=m.user_id, business_id=b.id, action=action))
    db.commit()
    return view(b, m)


@router.get("")
def businesses(u: User = auth, db: Session = dbdep):
    return [view(*r) for r in db.execute(owned(u).order_by(Business.created_at))]


def _business_quota(db: Session, u: User, *, lock: bool = False) -> dict:
    from .billing import ensure_subscription

    stmt = owned(u).where(Member.role == "owner")
    if lock:
        stmt = stmt.with_for_update()
    workspaces = db.execute(stmt).all()
    limit = 1
    plan_name = "Free"
    for workspace, _ in workspaces:
        if not workspace.suspended_at:
            sub, plan = ensure_subscription(db, workspace.id)
            if sub.status not in {"expired", "cancelled", "past_due"}:
                cand = min(plan.max_businesses, plan.max_chatbots)
                if cand > limit:
                    limit = cand
                    plan_name = plan.name
    owned_count = len(workspaces)
    return {
        "owned_businesses": owned_count,
        "business_limit": limit,
        "can_create": owned_count < limit,
        "plan_name": plan_name,
    }


@router.get("/quota")
def quota(u: User = auth, db: Session = dbdep):
    res = _business_quota(db, u, lock=False)
    db.commit()
    return res


@router.post("", status_code=201)
def create(data: Profile, u: User = auth, db: Session = dbdep):
    db.scalar(select(User.id).where(User.id == u.id).with_for_update())
    q = _business_quota(db, u, lock=True)
    if not q["can_create"]:
        raise HTTPException(
            403,
            f"Business limit reached ({q['owned_businesses']}/{q['business_limit']} on {q['plan_name']} plan). Upgrade your plan in Billing.",
        )
    b = Business(name=data.name)
    db.add(b)
    db.flush()
    m = Member(user_id=u.id, business_id=b.id, role="owner")
    db.add(m)
    return save(db, data, b, m, "business.created")


@router.get("/{business_id}")
def get(ctx=Depends(tenant)):
    return view(*ctx)


@router.put("/{business_id}")
def edit(data: Profile, ctx=Depends(tenant), db: Session = dbdep):
    b, m = ctx
    require(m, "owner", "admin")
    return save(db, data, b, m, "business.updated")


@router.delete("/{business_id}")
def remove(ctx=Depends(tenant), db: Session = dbdep):
    b, m = ctx
    require(m, "owner")
    b.deleted_at = now()
    db.add(Audit(actor=m.user_id, business_id=b.id, action="business.deleted"))
    db.commit()
    return {"ok": True}


@router.get("/{business_id}/members")
def members(ctx=Depends(tenant), db: Session = dbdep):
    return [
        dict(id=u.id, name=u.name, email=u.email, role=m.role)
        for u, m in db.execute(
            select(User, Member).join(Member).filter(Member.business_id == ctx[0].id)
        )
    ]


def _detect_image_mime(raw: bytes) -> str | None:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    return None


@router.post("/{business_id}/media/{kind}")
async def upload_media(
    kind: str,
    file: UploadFile,
    ctx=Depends(tenant),
    db: Session = dbdep,
):
    if kind not in ("logo", "avatar"):
        raise HTTPException(404, "Unsupported media kind.")
    b, m = ctx
    require(m, "owner", "admin")
    raw = await file.read(_MAX_ASSET_BYTES + 1)
    if not raw:
        raise HTTPException(422, "Choose an image file to upload.")
    if len(raw) > _MAX_ASSET_BYTES:
        raise HTTPException(413, "Image exceeds the 1 MB limit.")
    mime = _detect_image_mime(raw)
    if not mime:
        raise HTTPException(422, "Only PNG, JPEG, or WebP images are supported.")
    asset = db.scalar(
        select(BusinessAsset).filter_by(business_id=b.id, kind=kind).with_for_update()
    )
    if not asset:
        asset = BusinessAsset(business_id=b.id, kind=kind, mime_type=mime, data=raw)
        db.add(asset)
    else:
        asset.mime_type = mime
        asset.data = raw
    url = f"/api/v1/businesses/{b.id}/media/{kind}?v={int(time.time())}"
    profile = dict(b.profile or {})
    profile[kind] = url
    b.profile = profile
    db.add(Audit(actor=m.user_id, business_id=b.id, action=f"business.{kind}.uploaded"))
    db.commit()
    return {"url": url, "mime_type": mime}


@router.get("/{business_id}/media/{kind}")
def fetch_media(business_id: str, kind: str, db: Session = dbdep):
    if kind not in ("logo", "avatar"):
        raise HTTPException(404, "Not found.")
    row = db.execute(
        select(BusinessAsset)
        .join(Business, BusinessAsset.business_id == Business.id)
        .where(
            BusinessAsset.business_id == business_id,
            BusinessAsset.kind == kind,
            Business.deleted_at.is_(None),
            Business.suspended_at.is_(None),
        )
    ).scalar_one_or_none()
    if not row:
        raise HTTPException(404, "Media not found.")
    return Response(
        content=row.data,
        media_type=row.mime_type,
        headers={
            "Cache-Control": "public, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{business_id}/media/{kind}")
def delete_media(kind: str, ctx=Depends(tenant), db: Session = dbdep):
    if kind not in ("logo", "avatar"):
        raise HTTPException(404, "Unsupported media kind.")
    b, m = ctx
    require(m, "owner", "admin")
    db.execute(delete(BusinessAsset).filter_by(business_id=b.id, kind=kind))
    profile = dict(b.profile or {})
    profile[kind] = None
    b.profile = profile
    db.add(Audit(actor=m.user_id, business_id=b.id, action=f"business.{kind}.removed"))
    db.commit()
    return {"ok": True}
