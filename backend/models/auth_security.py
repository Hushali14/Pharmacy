from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import smtplib
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from fastapi import HTTPException

from config import GMAIL_APP_PASSWORD, GMAIL_USER
from models.database import create_auth_session, get_auth_session, revoke_auth_session

_VALIDATED_STAFF_ROLE: ContextVar[str | None] = ContextVar("validated_staff_role", default=None)
STAFF_SESSION_DURATION = timedelta(hours=24)

def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, _ = stored_hash.split("$")
        salt = bytes.fromhex(salt_hex)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(hash_password(password, salt), stored_hash)


def new_auth_session(account_type: str, account_id: str) -> dict:
    raw_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + STAFF_SESSION_DURATION
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    create_auth_session(token_hash, account_type, account_id, expires_at.replace(tzinfo=None))
    return {"token": raw_token, "expires_at": expires_at.isoformat()}


def find_auth_session(raw_token: str, account_type: str | None = None) -> dict | None:
    if not raw_token or len(raw_token) > 256:
        return None
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    return get_auth_session(token_hash, account_type)


def revoke_login_session(raw_token: str) -> None:
    if raw_token and len(raw_token) <= 256:
        revoke_auth_session(hashlib.sha256(raw_token.encode()).hexdigest())


def set_validated_staff_role(role: str):
    return _VALIDATED_STAFF_ROLE.set(role)


def reset_validated_staff_role(context_token) -> None:
    _VALIDATED_STAFF_ROLE.reset(context_token)


def has_validated_staff_role(role: str) -> bool:
    return _VALIDATED_STAFF_ROLE.get() == role


def require_admin_credential(password: str | None, configured_password: str) -> None:
    if has_validated_staff_role("admin"):
        return
    if not configured_password:
        raise HTTPException(503, "Admin login is not configured.")
    if not password or not hmac.compare_digest(password, configured_password):
        raise HTTPException(401, "Incorrect admin password.")


def send_password_reset_email(to_email: str, reset_url: str, account_label: str) -> None:
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        raise RuntimeError("Password recovery email is not configured on the server.")

    message = EmailMessage()
    message["Subject"] = "Password reset — NeuroVista Eye Care"
    message["From"] = GMAIL_USER
    message["To"] = to_email
    message.set_content(
        f"A password reset was requested for your {account_label} account.\n\n"
        f"Use this one-time link within 30 minutes:\n{reset_url}\n\n"
        "If you did not request this, ignore this email. Your password will not change."
    )

    with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as server:
        server.starttls()
        server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        server.send_message(message)
