from __future__ import annotations
import hashlib
import os
import re
import secrets
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from models.database import (
    create_user, get_user_by_username_or_contact, set_user_token,
)

router = APIRouter(prefix="/auth", tags=["Auth"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_PHONE_RE = re.compile(r"^\d{10}$")


def _hash_password(password: str, salt: bytes | None = None) -> str:
    """Simple, dependency-free password hashing: PBKDF2-SHA256 with a random
    salt, stored as 'salt_hex$hash_hex'. Good enough for a clinic-internal
    patient login — not meant to replace a full identity provider."""
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)
    return f"{salt.hex()}${digest.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, _ = stored_hash.split("$")
    except ValueError:
        return False
    salt = bytes.fromhex(salt_hex)
    return secrets.compare_digest(_hash_password(password, salt), stored_hash)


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
    }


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

    if get_user_by_username_or_contact(username) or get_user_by_username_or_contact(contact):
        raise HTTPException(409, "Username or contact already registered — try logging in instead.")

    password_hash = _hash_password(password)
    user_id = create_user(username, contact, contact_type, password_hash)
    token = secrets.token_hex(24)
    set_user_token(user_id, token)

    return _user_public({
        "id": user_id, "username": username, "contact": contact,
        "contact_type": contact_type, "token": token,
    })


@router.post("/login")
async def login(data: LoginRequest):
    user = get_user_by_username_or_contact(data.identifier.strip())
    if not user or not _verify_password(data.password, user["password_hash"]):
        raise HTTPException(401, "Incorrect username/contact or password.")

    token = secrets.token_hex(24)
    set_user_token(user["id"], token)
    user["token"] = token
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
        contact, contact_type = email, "email"
    else:
        raise HTTPException(400, "Sign-in token had neither a phone number nor an email.")

    user = get_user_by_firebase_uid(firebase_uid)
    if not user:
        user_id = create_firebase_user(firebase_uid, contact, contact_type, username=name)
        user = get_user_by_username_or_contact(contact)
        if not user:  # defensive — contact lookup should always find what we just inserted
            raise HTTPException(500, "Account created but could not be loaded — please try logging in again.")

    token = secrets.token_hex(24)
    set_user_token(user["id"], token)
    user["token"] = token
    return _user_public(user)
