"""First-time setup + sign-in for the doctor (admin) and pharmacy staff.

Flow for each role, once:
  1. POST /staff/otp/request   -> 6-digit code emailed to STAFF_ALLOWED_EMAIL
  2. POST /staff/otp/verify    -> short-lived setup token
  3. POST /staff/setup         -> staff creates their own username + password
Afterwards they just sign in with that username + password.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from config import (
    GMAIL_APP_PASSWORD, GMAIL_USER, SECRET_KEY, STAFF_ALLOWED_EMAIL,
    has_staff_env_credentials,
)
from models.auth_security import hash_password, new_auth_session
from models.database import (
    bump_staff_otp_attempts, create_auth_session, create_staff_account, expire_staff_otp,
    get_auth_session, get_staff_account, get_staff_otp, revoke_auth_session,
    revoke_account_sessions, save_staff_otp, staff_account_ready, staff_username_taken,
)
from staff_portal import require_portal_key

router = APIRouter(prefix="/staff", tags=["Staff"])

Role = Literal["admin", "pharmacy"]
_OTP_LIFETIME = timedelta(minutes=10)
_OTP_COOLDOWN = timedelta(seconds=60)
_OTP_WINDOW = timedelta(hours=1)
_OTP_MAX_PER_WINDOW = 5
_OTP_MAX_ATTEMPTS = 5
_SETUP_TOKEN_LIFETIME = timedelta(minutes=15)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _as_dt(value) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    return datetime.fromisoformat(str(value).replace("T", " ").split("+")[0])


def _hash_code(role: str, code: str) -> str:
    return hashlib.sha256(f"{role}:{code}:{SECRET_KEY}".encode()).hexdigest()


def _mask(email: str) -> str:
    name, _, domain = email.partition("@")
    return f"{name[:1]}{'•' * max(2, len(name) - 2)}{name[-1:]}@{domain}" if len(name) > 2 else f"{name[:1]}•@{domain}"


def _send_code(code: str, role: str) -> None:
    label = "Doctor (admin)" if role == "admin" else "Pharmacy"
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        # Local/dev fallback: show it to the person running the server.
        print(f"\n[STAFF SETUP] {label} verification code for {STAFF_ALLOWED_EMAIL}: {code}\n")
        return
    msg = EmailMessage()
    msg["Subject"] = f"{code} is your NeuroVista {label} setup code"
    msg["From"] = GMAIL_USER
    msg["To"] = STAFF_ALLOWED_EMAIL
    msg.set_content(
        f"Your NeuroVista {label} verification code is: {code}\n\n"
        "It expires in 10 minutes. If you did not request it, ignore this email."
    )
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as server:
        server.starttls()
        server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
        server.send_message(msg)


class RoleOnly(BaseModel):
    role: Role


class VerifyBody(BaseModel):
    role: Role
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class SetupBody(BaseModel):
    role: Role
    setup_token: str = Field(min_length=1, max_length=256)
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=8, max_length=256)


@router.get("/status")
async def status(role: Role, request: Request):
    require_portal_key(request)
    return {
        "setup_done": bool(staff_account_ready(role) or has_staff_env_credentials(role)),
        "email_hint": _mask(STAFF_ALLOWED_EMAIL),
    }


@router.post("/otp/request")
async def otp_request(data: RoleOnly, request: Request):
    require_portal_key(request)
    if staff_account_ready(data.role) or has_staff_env_credentials(data.role):
        raise HTTPException(409, "This account is already set up. Please sign in.")
    now = _now()
    existing = get_staff_otp(data.role)
    window_start, sent = now, 1
    if existing:
        if now - _as_dt(existing["last_sent_at"]) < _OTP_COOLDOWN:
            raise HTTPException(429, "Please wait a minute before requesting another code.")
        if now - _as_dt(existing["window_start"]) < _OTP_WINDOW:
            window_start = _as_dt(existing["window_start"])
            sent = existing["sent_in_window"] + 1
            if sent > _OTP_MAX_PER_WINDOW:
                raise HTTPException(429, "Too many codes requested. Try again in an hour.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    try:
        _send_code(code, data.role)
    except (OSError, smtplib.SMTPException) as exc:
        print(f"Staff OTP email failed: {type(exc).__name__}")
        raise HTTPException(503, "Could not send the verification email. Check the Gmail settings on the server.")
    save_staff_otp(data.role, _hash_code(data.role, code), now + _OTP_LIFETIME, now, window_start, sent)
    return {"ok": True, "email_hint": _mask(STAFF_ALLOWED_EMAIL)}


@router.post("/otp/verify")
async def otp_verify(data: VerifyBody, request: Request):
    require_portal_key(request)
    if staff_account_ready(data.role) or has_staff_env_credentials(data.role):
        raise HTTPException(409, "This account is already set up. Please sign in.")
    rec = get_staff_otp(data.role)
    if not rec or _as_dt(rec["expires_at"]) <= _now():
        raise HTTPException(400, "That code has expired. Request a new one.")
    if rec["attempts"] >= _OTP_MAX_ATTEMPTS:
        expire_staff_otp(data.role)
        raise HTTPException(429, "Too many wrong attempts. Request a new code.")
    if not hmac.compare_digest(rec["code_hash"], _hash_code(data.role, data.code)):
        bump_staff_otp_attempts(data.role)
        raise HTTPException(400, "Incorrect code.")
    expire_staff_otp(data.role)  # single use
    raw = secrets.token_urlsafe(32)
    create_auth_session(
        hashlib.sha256(raw.encode()).hexdigest(), f"setup_{data.role}", data.role,
        _now() + _SETUP_TOKEN_LIFETIME,
    )
    return {"ok": True, "setup_token": raw}


@router.post("/setup")
async def setup(data: SetupBody, request: Request):
    require_portal_key(request)
    token_hash = hashlib.sha256(data.setup_token.encode()).hexdigest()
    if not get_auth_session(token_hash, f"setup_{data.role}"):
        raise HTTPException(401, "Email verification expired. Start again.")
    username = data.username.strip()
    if len(username) < 3 or any(ch.isspace() for ch in username):
        raise HTTPException(400, "Username must be at least 3 characters with no spaces.")
    if staff_username_taken(username, data.role):
        raise HTTPException(409, "That username is already taken. Choose another.")
    try:
        created = create_staff_account(
            data.role, username, hash_password(data.password), STAFF_ALLOWED_EMAIL,
        )
    except Exception as exc:  # unique-constraint races etc.
        print(f"Staff setup failed: {type(exc).__name__}")
        raise HTTPException(409, "Could not create the account. Try a different username.")
    revoke_auth_session(token_hash)
    if not created:
        raise HTTPException(409, "This account is already set up. Please sign in.")
    revoke_account_sessions(data.role, data.role)  # drop any stale sessions
    session = new_auth_session(data.role, data.role)
    return {
        "ok": True, "role": data.role, "username": username,
        "token": session["token"], "expires_at": session["expires_at"],
    }
