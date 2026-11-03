from __future__ import annotations
import hashlib
import hmac
import re
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from models.database import (
    create_user, get_user_by_username_or_contact, set_user_token,
    get_user_by_contact, get_staff_account_by_recovery_email,
    count_recent_password_resets, create_password_reset_token,
    discard_password_reset_token, consume_password_reset_token,
    set_user_firebase_uid,
    get_user_by_id, get_staff_account,
)
from models.auth_security import (
    hash_password, verify_password, send_password_reset_email, new_auth_session,
    find_auth_session, revoke_login_session,
)
from staff_portal import require_portal_key
from config import (
    STAFF_ALLOWED_EMAIL, APP_PUBLIC_URL, FIREBASE_API_KEY, FIREBASE_AUTH_DOMAIN, FIREBASE_PROJECT_ID,
    FIREBASE_STORAGE_BUCKET, FIREBASE_MESSAGING_SENDER_ID, FIREBASE_APP_ID,
    FIREBASE_SERVICE_ACCOUNT_JSON, SECRET_KEY, GMAIL_USER, GMAIL_APP_PASSWORD,
    staff_env_credentials,
)

router = APIRouter(prefix="/auth", tags=["Auth"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^\d{10}$")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash_password(password: str, salt: bytes | None = None) -> str:
    return hash_password(password, salt)


def _verify_password(password: str, stored_hash: str) -> bool:
    return verify_password(password, stored_hash)


def _detect_contact_type(contact: str) -> str | None:
    contact = contact.strip()
    if _EMAIL_RE.match(contact):
        return "email"
    digits = re.sub(r"\D", "", contact)
    if _PHONE_RE.match(digits):
        return "phone"
    return None


class SignupRequest(BaseModel):
    username: str
    contact: str          # email address OR 10-digit mobile number
    password: str


class LoginRequest(BaseModel):
    identifier: str        # username OR contact
    password: str


def _user_public(user: dict) -> dict:
    return {
        "id": user["id"],
        "username": user["username"],
        "contact": user["contact"],
        "contact_type": user["contact_type"],
        "token": user["token"],
        "expires_at": user.get("expires_at"),
    }


def _serialize_expiry(value) -> str:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    value = str(value)
    return value if value.endswith("Z") or "+" in value else value.replace(" ", "T") + "Z"


@router.post("/signup")
async def signup(data: SignupRequest):
    username = data.username.strip()
    contact = data.contact.strip()
    password = data.password

    if len(username) < 3:
        raise HTTPException(400, "Username should be at least 3 characters.")
    if len(password) < 6:
        raise HTTPException(400, "Password should be at least 6 characters.")

    contact_type = _detect_contact_type(contact)
    if not contact_type:
        raise HTTPException(400, "Enter a valid email address or a 10-digit mobile number.")
    if contact_type == "phone":
        contact = re.sub(r"\D", "", contact)[-10:]  # normalize to plain 10 digits
    else:
        contact = contact.casefold()

    if get_user_by_username_or_contact(username) or get_user_by_contact(contact):
        raise HTTPException(409, "Username or contact already registered — try logging in instead.")

    password_hash = _hash_password(password)
    user_id = create_user(username, contact, contact_type, password_hash)
    session = new_auth_session("patient", str(user_id))
    token = session["token"]
    set_user_token(user_id, token)

    return _user_public({
        "id": user_id, "username": username, "contact": contact,
        "contact_type": contact_type, "token": token, "expires_at": session["expires_at"],
    })


@router.post("/login")
async def login(data: LoginRequest):
    user = get_user_by_username_or_contact(data.identifier.strip())
    if not user or not _verify_password(data.password, user["password_hash"]):
        raise HTTPException(401, "Incorrect username/contact or password.")

    session = new_auth_session("patient", str(user["id"]))
    token = session["token"]
    set_user_token(user["id"], token)
    user["token"] = token
    user["expires_at"] = session["expires_at"]
    return _user_public(user)


# ── Firebase login (Google Sign-In / Phone OTP) ─────────────────────────────
# The frontend does the actual Google popup / OTP-send-and-verify flow via
# the Firebase JS SDK (see frontend/static/js/firebase-client.js) and ends
# up with a short-lived Firebase ID token. This endpoint verifies that
# token server-side, then finds-or-creates our own `users` row and issues
# our own session token — exactly the same token shape the password flow
# returns, so the rest of the app (which just checks `token`) doesn't need
# to know or care which login method was used.

class FirebaseLoginRequest(BaseModel):
    id_token: str


@router.get("/firebase-config")
async def firebase_config():
    config = {
        "apiKey": FIREBASE_API_KEY,
        "authDomain": FIREBASE_AUTH_DOMAIN,
        "projectId": FIREBASE_PROJECT_ID,
        "storageBucket": FIREBASE_STORAGE_BUCKET,
        "messagingSenderId": FIREBASE_MESSAGING_SENDER_ID,
        "appId": FIREBASE_APP_ID,
    }
    configured = all(value.strip() for value in config.values())
    return {
        "configured": configured,
        "serverVerificationConfigured": bool(FIREBASE_SERVICE_ACCOUNT_JSON.strip()),
        "config": config,
    }


@router.post("/firebase-login")
async def firebase_login(data: FirebaseLoginRequest):
    from models.firebase_admin_setup import verify_firebase_token
    from models.database import get_user_by_firebase_uid, create_firebase_user

    try:
        claims = verify_firebase_token(data.id_token)
    except ValueError as e:
        raise HTTPException(401, str(e))

    firebase_uid = claims["uid"]
    email = claims.get("email")
    phone = claims.get("phone_number")  # E.164, e.g. '+919876543210'
    name = claims.get("name")

    if phone:
        contact, contact_type = re.sub(r"\D", "", phone)[-10:], "phone"
    elif email:
        if claims.get("email_verified") is not True:
            raise HTTPException(403, "Use a verified Google email address to sign in.")
        contact, contact_type = email.strip().casefold(), "email"
    else:
        raise HTTPException(400, "Sign-in token had neither a phone number nor an email.")

    user = get_user_by_firebase_uid(firebase_uid)
    if not user:
        existing = get_user_by_contact(contact)
        if existing:
            existing_uid = existing.get("firebase_uid")
            if existing_uid and existing_uid != firebase_uid:
                raise HTTPException(
                    409,
                    "This contact is already linked to a different sign-in account. Contact the clinic for help.",
                )
            if not set_user_firebase_uid(existing["id"], firebase_uid):
                raise HTTPException(409, "Could not link this sign-in account. Please try again.")
            user = get_user_by_firebase_uid(firebase_uid)
        else:
            create_firebase_user(firebase_uid, contact, contact_type, username=name)
            user = get_user_by_firebase_uid(firebase_uid)
            if not user:
                user = get_user_by_username_or_contact(contact)
            if not user:
                raise HTTPException(
                    500,
                    "Account created but could not be loaded — please try logging in again.",
                )

    if not user:
        raise HTTPException(500, "Could not load this account. Please try signing in again.")
    session = new_auth_session("patient", str(user["id"]))
    token = session["token"]
    set_user_token(user["id"], token)
    user["token"] = token
    user["expires_at"] = session["expires_at"]
    return _user_public(user)


class FirebaseStaffLoginRequest(BaseModel):
    id_token: str
    role: Literal["admin", "pharmacy"]


def _new_staff_session(role: str, username: str) -> dict:
    session = new_auth_session(role, role)
    return {
        "ok": True,
        "role": role,
        "username": username,
        "token": session["token"],
        "expires_at": session["expires_at"],
    }


@router.post("/firebase-staff-login")
async def firebase_staff_login(data: FirebaseStaffLoginRequest, request: Request):
    require_portal_key(request)
    from models.firebase_admin_setup import verify_firebase_token

    try:
        claims = verify_firebase_token(data.id_token)
    except ValueError as exc:
        raise HTTPException(401, str(exc))
    email = claims.get("email")
    if claims.get("email_verified") is not True or not isinstance(email, str):
        raise HTTPException(403, "Use a verified Google email address for staff sign-in.")
    account = get_staff_account_by_recovery_email(data.role, email)
    if (not account or not account.get("setup_done")
            or email.strip().casefold() != STAFF_ALLOWED_EMAIL):
        raise HTTPException(403, "This Google account is not authorized for this staff portal.")
    return _new_staff_session(data.role, account["username"])


class SessionRequest(BaseModel):
    token: str = Field(min_length=1, max_length=256)
    account_type: Literal["patient", "admin", "pharmacy"]

@router.post("/session")
async def validate_session(data: SessionRequest):
    session = find_auth_session(data.token, data.account_type)
    if not session:
        raise HTTPException(401, "Your 24-hour session has expired. Please sign in again.")
    if data.account_type == "patient":
        user = get_user_by_id(int(session["account_id"]))
        if not user:
            revoke_login_session(data.token)
            raise HTTPException(401, "Account is unavailable. Please sign in again.")
        user["token"] = data.token
        user["expires_at"] = _serialize_expiry(session["expires_at"])
        return _user_public(user)

    account = get_staff_account(data.account_type)
    if account and account.get("setup_done"):
        username = account["username"]
    else:
        username, password = staff_env_credentials(data.account_type)
        if not username or not password:
            revoke_login_session(data.token)
            raise HTTPException(401, "Staff account is unavailable. Please sign in again.")
    return {
        "ok": True,
        "role": data.account_type,
        "username": username,
        "expires_at": _serialize_expiry(session["expires_at"]),
    }


class LogoutRequest(BaseModel):
    token: str = Field(min_length=1, max_length=256)


@router.post("/logout")
async def logout(data: LogoutRequest):
    revoke_login_session(data.token)
    return {"ok": True}


class PasswordRecoveryRequest(BaseModel):
    account_type: Literal["patient", "admin", "pharmacy"]
    email: str = Field(min_length=5, max_length=254)


class PasswordResetRequest(BaseModel):
    token: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


_RESET_GENERIC_MESSAGE = (
    "If an account matches that email, password reset instructions have been sent."
)
_RESET_WINDOW = timedelta(minutes=15)
_RESET_LIFETIME = timedelta(minutes=30)
_RESET_REQUEST_LIMIT = 3
_RESET_IP_LIMIT = 10


@router.post("/password/forgot")
async def forgot_password(data: PasswordRecoveryRequest, request: Request):
    email = data.email.strip()
    if not _EMAIL_RE.match(email):
        raise HTTPException(400, "Enter a valid email address.")
    if not SECRET_KEY:
        raise HTTPException(503, "Password recovery is unavailable until SECRET_KEY is configured.")
    if not GMAIL_USER or not GMAIL_APP_PASSWORD or not APP_PUBLIC_URL:
        raise HTTPException(
            503,
            "Email recovery is not configured. Set GMAIL_USER, GMAIL_APP_PASSWORD, and APP_PUBLIC_URL.",
        )

    account = None
    if data.account_type == "patient":
        account = get_user_by_contact(email.casefold())
        if account and (
            account.get("contact_type") != "email"
            or not account.get("password_hash")
            or account.get("auth_provider", "password") != "password"
        ):
            account = None
        account_id = str(account["id"]) if account else ""
        recipient = account.get("contact") if account else ""
        label = "patient"
    else:
        account = get_staff_account_by_recovery_email(data.account_type, email)
        account_id = data.account_type if account else ""
        recipient = account.get("recovery_email") if account else ""
        label = "admin" if data.account_type == "admin" else "pharmacy"

    if not account:
        return {"message": _RESET_GENERIC_MESSAGE}

    request_key = hmac.new(
        SECRET_KEY.encode(), f"account:{data.account_type}:{account_id}".encode(),
        hashlib.sha256,
    ).hexdigest()
    request_ip = hmac.new(
        SECRET_KEY.encode(),
        f"ip:{request.client.host if request.client else 'unknown'}".encode(),
        hashlib.sha256,
    ).hexdigest()
    recent = count_recent_password_resets(request_key, request_ip, _utcnow() - _RESET_WINDOW)
    if recent["account"] >= _RESET_REQUEST_LIMIT or recent["ip"] >= _RESET_IP_LIMIT:
        return {"message": _RESET_GENERIC_MESSAGE}

    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode()).hexdigest()
    create_password_reset_token(
        token_hash,
        data.account_type,
        account_id,
        request_key,
        request_ip,
        _utcnow() + _RESET_LIFETIME,
    )
    reset_url = f"{APP_PUBLIC_URL}/reset-password.html#token={raw_token}"
    if not isinstance(recipient, str) or not recipient:
        discard_password_reset_token(token_hash)
        return {"message": _RESET_GENERIC_MESSAGE}
    try:
        send_password_reset_email(recipient, reset_url, label)
    except (OSError, smtplib.SMTPException, RuntimeError, ValueError) as exc:
        discard_password_reset_token(token_hash)
        print(f"Password recovery email delivery failed ({data.account_type}): {type(exc).__name__}")
        return {"message": _RESET_GENERIC_MESSAGE}

    return {"message": _RESET_GENERIC_MESSAGE}


@router.post("/password/reset")
async def reset_password(data: PasswordResetRequest):
    if len(data.new_password) < 8:
        raise HTTPException(400, "Password must be at least 8 characters.")
    if len(data.new_password) > 256:
        raise HTTPException(400, "Password is too long.")
    if not data.token or len(data.token) > 256:
        raise HTTPException(400, "This reset link is invalid or has expired.")

    token_hash = hashlib.sha256(data.token.encode()).hexdigest()
    account = consume_password_reset_token(
        token_hash,
        hash_password(data.new_password),
        _utcnow(),
    )
    if not account:
        raise HTTPException(400, "This reset link is invalid, expired, or already used.")
    return {"ok": True, "account_type": account["account_type"]}
