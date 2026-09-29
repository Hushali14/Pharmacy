from __future__ import annotations
"""
Lazy Firebase Admin SDK init. Only used to VERIFY identity tokens the
Firebase JS SDK issues client-side after Google Sign-In or Phone OTP —
this backend never talks to Firebase for anything else. Patient data,
the database, and the ML models all stay exactly where they already are.
"""
import json
from typing import Optional
from config import FIREBASE_SERVICE_ACCOUNT_JSON

_app = None
_init_error: Optional[str] = None


def _ensure_initialized():
    global _app, _init_error
    if _app is not None or _init_error is not None:
        return
    if not FIREBASE_SERVICE_ACCOUNT_JSON.strip():
        _init_error = "FIREBASE_SERVICE_ACCOUNT_JSON not set"
        return
    try:
        import firebase_admin
        from firebase_admin import credentials
        cred_dict = json.loads(FIREBASE_SERVICE_ACCOUNT_JSON)
        cred = credentials.Certificate(cred_dict)
        _app = firebase_admin.initialize_app(cred)
    except Exception as e:
        _init_error = f"Firebase Admin init failed: {e}"


def verify_firebase_token(id_token: str) -> dict:
    """Returns the decoded token claims (uid, phone_number and/or email,
    etc.) or raises ValueError with a message safe to show the caller."""
    _ensure_initialized()
    if _init_error:
        raise ValueError(_init_error)
    from firebase_admin import auth as firebase_auth
    try:
        return firebase_auth.verify_id_token(id_token)
    except Exception as e:
        raise ValueError(f"Invalid or expired sign-in token: {e}")
