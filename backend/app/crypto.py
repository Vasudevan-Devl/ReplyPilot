"""Symmetric credential encryption and webhook HMAC signature verification."""

import base64
import hashlib
import hmac
from cryptography.fernet import Fernet, InvalidToken
from .config import settings


def _fernet() -> Fernet:
    if settings.credential_encryption_key:
        raw = settings.credential_encryption_key.encode()
        try:
            return Fernet(raw)
        except ValueError:
            digest = hashlib.sha256(raw).digest()
            return Fernet(base64.urlsafe_b64encode(digest))
    digest = hashlib.sha256(
        ("replypilot-credentials:" + settings.secret_key).encode()
    ).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(value: str) -> str:
    if not value:
        return ""
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(token: str) -> str:
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored channel credential.") from exc


def verify_meta_signature(raw_body: bytes, header_value: str | None, secret: str) -> bool:
    if not secret or not header_value or not header_value.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, header_value.strip())
