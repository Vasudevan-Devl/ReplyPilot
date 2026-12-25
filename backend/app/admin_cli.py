"""Provision and manage independent ReplyPilot Platform Admins."""

from __future__ import annotations

import argparse
import sys

from argon2 import PasswordHasher
from sqlalchemy import select

from .admin_models import AdminSession, PlatformAdmin
from .database import Session

ph = PasswordHasher()


def main() -> int:
    parser = argparse.ArgumentParser(description="ReplyPilot Platform Admin CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_create = sub.add_parser("create", help="Create or update a platform admin")
    p_create.add_argument("email", help="Platform admin email")
    p_create.add_argument("--name", default="Platform Owner", help="Display name")
    p_create.add_argument("--password", required=True, help="Admin password (min 12 chars)")
    p_create.add_argument("--role", default="owner", choices=["owner", "admin", "support"])

    p_deactivate = sub.add_parser("deactivate", help="Disable a platform admin")
    p_deactivate.add_argument("email")

    p_activate = sub.add_parser("activate", help="Enable a platform admin")
    p_activate.add_argument("email")

    p_disable_mfa = sub.add_parser("disable-mfa", help="Emergency MFA reset for a platform admin")
    p_disable_mfa.add_argument("email")

    sub.add_parser("list", help="List platform admins")

    args = parser.parse_args()
    with Session() as db:
        if args.cmd == "list":
            admins = db.scalars(select(PlatformAdmin).order_by(PlatformAdmin.created_at)).all()
            if not admins:
                print("No platform admins found.")
                return 0
            for a in admins:
                print(f"{a.email} | role={a.role} | active={a.active} | mfa={a.mfa_enabled} | id={a.id}")
            return 0

        email = args.email.strip().lower()
        admin = db.scalar(select(PlatformAdmin).filter_by(email=email))

        if args.cmd == "create":
            if len(args.password) < 12:
                print("Password must be at least 12 characters.", file=sys.stderr)
                return 1
            if admin:
                admin.name = args.name.strip() or admin.name
                admin.password_hash = ph.hash(args.password)
                admin.role = args.role
                admin.active = True
                print(f"Updated platform admin {email} (role={admin.role})")
            else:
                admin = PlatformAdmin(
                    name=args.name.strip(),
                    email=email,
                    password_hash=ph.hash(args.password),
                    role=args.role,
                    active=True,
                )
                db.add(admin)
                print(f"Created platform admin {email} (role={admin.role})")
            db.commit()
            return 0

        if not admin:
            print(f"Platform admin not found: {email}", file=sys.stderr)
            return 1

        if args.cmd == "deactivate":
            admin.active = False
            for s in db.scalars(select(AdminSession).filter_by(admin_id=admin.id, revoked=False)).all():
                s.revoked = True
            db.commit()
            print(f"Deactivated {email}")
        elif args.cmd == "activate":
            admin.active = True
            db.commit()
            print(f"Activated {email}")
        elif args.cmd == "disable-mfa":
            admin.mfa_enabled = False
            admin.mfa_secret_encrypted = None
            db.commit()
            print(f"MFA disabled for {email}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
