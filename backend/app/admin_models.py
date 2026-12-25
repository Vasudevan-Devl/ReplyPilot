"""Platform Super Admin models: independent platform admins, sessions, audit logs, settings, worker heartbeats, and support tickets."""

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, JSON, String, Text
from .models import Record, ref


class PlatformAdmin(Record):
    __tablename__ = "platform_admins"
    name = Column(String(120), nullable=False)
    email = Column(String(254), unique=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    role = Column(String(32), nullable=False, default="admin")
    active = Column(Boolean, nullable=False, default=True)
    mfa_enabled = Column(Boolean, nullable=False, default=False)
    mfa_secret_encrypted = Column(Text, nullable=True)
    last_login_at = Column(DateTime, nullable=True)


class AdminSession(Record):
    __tablename__ = "admin_sessions"
    admin_id = Column(
        String(36),
        ForeignKey("platform_admins.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash = Column(String(64), unique=True, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    revoked = Column(Boolean, nullable=False, default=False)
    ip_address = Column(String(64), nullable=True)
    user_agent = Column(String(255), nullable=True)


class AdminAuditLog(Record):
    __tablename__ = "admin_audit_logs"
    admin_id = Column(
        String(36),
        ForeignKey("platform_admins.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    actor_email = Column(String(254), nullable=False, default="system")
    action = Column(String(80), nullable=False, index=True)
    target_type = Column(String(40), nullable=False, default="platform")
    target_id = Column(String(64), nullable=True, index=True)
    details = Column(JSON, nullable=False, default=dict)
    ip_address = Column(String(64), nullable=True)


class PlatformSetting(Record):
    __tablename__ = "platform_settings"
    key = Column(String(80), unique=True, nullable=False)
    value = Column(JSON, nullable=False, default=dict)
    description = Column(String(240), nullable=False, default="")
    updated_by_admin_id = Column(
        String(36), ForeignKey("platform_admins.id", ondelete="SET NULL"), nullable=True
    )


class WorkerHeartbeat(Record):
    __tablename__ = "worker_heartbeats"
    worker_name = Column(String(80), unique=True, nullable=False)
    status = Column(String(24), nullable=False, default="healthy")
    last_seen_at = Column(DateTime, nullable=False)
    last_job_at = Column(DateTime, nullable=True)
    details = Column(JSON, nullable=False, default=dict)


class SupportTicket(Record):
    __tablename__ = "support_tickets"
    business_id = ref("businesses")
    user_id = Column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    assigned_admin_id = Column(
        String(36),
        ForeignKey("platform_admins.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    subject = Column(String(160), nullable=False)
    message = Column(Text, nullable=False)
    status = Column(String(24), nullable=False, default="open")
    priority = Column(String(16), nullable=False, default="normal")
    admin_reply = Column(Text, nullable=False, default="")
    first_response_at = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)


class SupportTicketMessage(Record):
    __tablename__ = "support_ticket_messages"
    ticket_id = Column(
        String(36),
        ForeignKey("support_tickets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    business_id = ref("businesses")
    sender_type = Column(String(24), nullable=False)
    sender_id = Column(String(36), nullable=True)
    sender_name = Column(String(120), nullable=False, default="")
    is_internal = Column(Boolean, nullable=False, default=False)
    body = Column(Text, nullable=False)


class Enquiry(Record):
    __tablename__ = "public_enquiries"
    name = Column(String(120), nullable=False)
    email = Column(String(254), nullable=False)
    company = Column(String(120), nullable=False)
    message = Column(Text, nullable=False)
