"""Hidden staff portal: secret URL key, 404 page, and login throttling.

The doctor (admin) and pharmacy pages are never served from a public path.
They are only reachable at  /s/<STAFF_PORTAL_KEY>/admin  and
/s/<STAFF_PORTAL_KEY>/pharmacy.  Anyone else gets an ordinary 404 page.
"""
from __future__ import annotations

import hmac
import os
import secrets
import sys
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse

from config import DB_NAME, PORT, STAFF_PORTAL_KEY

_KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(DB_NAME)), ".staff_portal_key")


def _load_key() -> str:
    if STAFF_PORTAL_KEY:
        return STAFF_PORTAL_KEY
    try:
        with open(_KEY_FILE, encoding="utf-8") as fh:
            key = fh.read().strip()
            if len(key) >= 16:
                return key
    except OSError:
        pass
    key = secrets.token_urlsafe(24)
    try:
        with open(_KEY_FILE, "w", encoding="utf-8") as fh:
            fh.write(key)
        try:
            os.chmod(_KEY_FILE, 0o600)
        except OSError:
            pass
    except OSError:
        print("[WARNING] Could not save the staff portal key; set STAFF_PORTAL_KEY in .env so it stays stable.")
    return key


PORTAL_KEY = _load_key()


def portal_key_ok(candidate: str | None) -> bool:
    return bool(candidate) and hmac.compare_digest(str(candidate), PORTAL_KEY)


def require_portal_key(request: Request) -> None:
    """Staff auth endpoints behave as if they do not exist without the key."""
    if not portal_key_ok(request.headers.get("x-portal-key", "")):
        raise HTTPException(404, "Not Found")


def portal_url(role: str, host: str = "127.0.0.1", port: int | None = None) -> str:
    return f"http://{host}:{port or PORT}/s/{PORTAL_KEY}/{role}"


# ── 404 page ────────────────────────────────────────────────────────────────
NOT_FOUND_HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0"/>
<meta name="robots" content="noindex"/>
<title>404 — Page not found</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{min-height:100vh;display:grid;place-items:center;background:#f5f8fa;color:#12384d;
       font-family:system-ui,-apple-system,'Segoe UI',Roboto,sans-serif;padding:24px;text-align:center}
  .code{font-size:clamp(72px,16vw,140px);font-weight:700;line-height:1;color:#087c99;letter-spacing:-.04em}
  h1{margin:14px 0 8px;font-size:22px}
  p{color:#5a707b;font-size:14px;line-height:1.6;max-width:360px;margin:0 auto 24px}
  a{display:inline-block;padding:12px 20px;border-radius:3px;background:#12384d;color:#fff;
    text-decoration:none;font-size:13px;font-weight:600}
  a:hover{background:#087c99}
</style></head>
<body><main>
  <div class="code">404</div>
  <h1>Page not found</h1>
  <p>The page you are looking for doesn't exist or has been moved.</p>
  <a href="/">Back to home</a>
</main></body></html>"""


def not_found_response(request: Request):
    if "text/html" in request.headers.get("accept", ""):
        return HTMLResponse(NOT_FOUND_HTML, status_code=404, headers={"Cache-Control": "no-store"})
    return JSONResponse({"detail": "Not Found"}, status_code=404)


# ── Login throttling (per client IP + role, in memory) ──────────────────────
_FAIL_WINDOW = 15 * 60
_FAIL_LIMIT = 6
_failures: dict[tuple[str, str], deque] = defaultdict(deque)


def _client(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def check_login_throttle(request: Request, role: str) -> None:
    q = _failures[(_client(request), role)]
    now = time.time()
    while q and now - q[0] > _FAIL_WINDOW:
        q.popleft()
    if len(q) >= _FAIL_LIMIT:
        raise HTTPException(429, "Too many failed attempts. Please wait 15 minutes and try again.")


def record_login_failure(request: Request, role: str) -> None:
    _failures[(_client(request), role)].append(time.time())


def clear_login_failures(request: Request, role: str) -> None:
    _failures.pop((_client(request), role), None)


if __name__ == "__main__":
    # Used by the .bat launchers:  python staff_portal.py admin
    role = sys.argv[1] if len(sys.argv) > 1 else "admin"
    print(portal_url(role))
