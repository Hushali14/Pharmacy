from __future__ import annotations
import os, sys
sys.path.insert(0, os.path.dirname(__file__))

from dotenv import load_dotenv
load_dotenv()

import requests
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.middleware.cors import CORSMiddleware
from starlette.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles

from models.database import init_db
from models.pharmacy import init_pharmacy_db
from routers import (
    patients, files, admin,
    voice as voice_router,
    auth as auth_router,
    exam as exam_router,
    papilledema as papilledema_router,
    insights as insights_router,
    reminders as reminders_router,
    handoff as handoff_router,
    assistant as assistant_router,
    context as context_router,
    orchestrator as orchestrator_router,
    medications as medications_router,
    referrals as referrals_router,
    care_gaps as care_gaps_router,
    accessibility as accessibility_router,
    receptionist as receptionist_router,
    coding as coding_router,
    pharmacy as pharmacy_router,
    staff_auth as staff_auth_router,
)
from staff_portal import PORTAL_KEY, not_found_response, portal_key_ok, portal_url
from config import UPLOAD_FOLDER, PORT, STAFF_ALLOWED_EMAIL
from models.auth_security import (
    find_auth_session, reset_validated_staff_role, set_validated_staff_role,
)

# AUTHENTICATION DEBUG MODE
DEBUG_AUTH = os.getenv("DEBUG_AUTH", "false").lower() == "true"

if DEBUG_AUTH:
    print("\n" + "=" * 45)
    print("       AUTHENTICATION DEBUG MODE")
    print("=" * 45)

    print("\n[ADMIN CREDENTIALS]")
    print("Username:", os.getenv("ADMIN_USERNAME"))
    print("Password:", os.getenv("ADMIN_PASSWORD"))

    print("\n[PHARMACY CREDENTIALS]")
    print("Username:", os.getenv("PHARMACY_USERNAME"))
    print("Password:", os.getenv("PHARMACY_PASSWORD"))

    print("\n" + "=" * 45)

app = FastAPI(
    title="NeuroVista AI",
    description="Neuro-Ophthalmology AI Platform — Dr. Trupti Kadam Lambat, NeuroVista Eye Care",
    version="2.0.0",
    docs_url=None,      # API map is not published
    redoc_url=None,
    openapi_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

_ADMIN_ONLY_PREFIXES = (
    "/api/admin", "/api/exam", "/api/papilledema", "/api/assistant",
    "/api/context", "/api/coding", "/api/care-gaps", "/api/handoff",
    "/api/insights", "/api/reminders", "/api/referrals", "/api/orchestrator",
    "/api/medications",
)


def _staff_role_for_request(request: Request) -> str | None:
    path = request.url.path
    if path.startswith("/api/pharmacy/"):
        return "pharmacy"
    if path.startswith(_ADMIN_ONLY_PREFIXES):
        return "admin"
    if request.method == "GET" and path.startswith("/api/files/") and path.endswith("/download"):
        return "admin"
    return None


@app.middleware("http")
async def require_daily_staff_session(request: Request, call_next):
    path = request.url.path
    if path in {"/api/admin/login", "/api/pharmacy/login"} or path.startswith("/api/staff/"):
        return await call_next(request)
    role = _staff_role_for_request(request)
    if not role:
        return await call_next(request)

    session = find_auth_session(request.headers.get("x-staff-session", ""), role)
    if not session:
        return JSONResponse(
            status_code=401,
            content={"detail": "Your 24-hour staff session expired. Please sign in again."},
        )

    context_token = set_validated_staff_role(role)
    try:
        return await call_next(request)
    finally:
        reset_validated_staff_role(context_token)


@app.on_event("startup")
async def startup():
    await run_in_threadpool(init_db)
    await run_in_threadpool(init_pharmacy_db)
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    print("NeuroVista AI v2.0 started")
    print("Staff portals are hidden. Open them ONLY with these private links:")
    print("   Doctor   :", portal_url("admin", port=PORT))
    print("   Pharmacy :", portal_url("pharmacy", port=PORT))
    print(f"   (setup / unlock email: {STAFF_ALLOWED_EMAIL})")


app.include_router(patients.router, prefix="/api")
app.include_router(files.router, prefix="/api")
app.include_router(admin.router, prefix="/api")
app.include_router(voice_router.router, prefix="/api")
app.include_router(auth_router.router, prefix="/api")
app.include_router(exam_router.router, prefix="/api")
app.include_router(papilledema_router.router, prefix="/api")
app.include_router(insights_router.router, prefix="/api")      # A10 Clinical Insights + A15 Result Insights
app.include_router(reminders_router.router, prefix="/api")     # A08 Appointment Reminder Agent
app.include_router(handoff_router.router, prefix="/api")       # A42 Human Handoff Coordinator
app.include_router(assistant_router.router, prefix="/api")     # A13 Clinical Assistant Agent
app.include_router(context_router.router, prefix="/api")       # A41 Context Manager Agent + Family Sharing + A06 Family Navigator
app.include_router(orchestrator_router.router, prefix="/api") # A39 Master Orchestrator + A40 Health Monitor + A41 Context API
app.include_router(medications_router.router, prefix="/api")  # A04 Medication Reminder Agent
app.include_router(referrals_router.router, prefix="/api")    # A11 Referral Drafting Agent
app.include_router(care_gaps_router.router, prefix="/api")    # A12 Care Gap Agent
app.include_router(accessibility_router.router, prefix="/api") # A07 Accessibility Agent
app.include_router(receptionist_router.router, prefix="/api")  # A01 Receptionist Agent
app.include_router(coding_router.router, prefix="/api")        # A16 Clinical Coding Agent
app.include_router(pharmacy_router.router, prefix="/api")
app.include_router(staff_auth_router.router, prefix="/api")


@app.get("/api/health", tags=["System"])
async def health():
    return {
        "status": "ok",
        "service": "NeuroVista AI",
        "version": "2.0.0",
        "clinic": "NeuroVista Eye Care",
    }


OCT_AI_API_URL = os.getenv("OCT_AI_API_URL", "").rstrip("/")


@app.post("/api/oct/analyze")
async def proxy_oct_analyze(file: UploadFile = File(...)):
    target_url = os.getenv("OCT_AI_API_URL", "").rstrip("/") or OCT_AI_API_URL
    if not target_url:
        raise HTTPException(status_code=503, detail="OCT_AI_API_URL is not configured in .env")
    content = await file.read()
    try:
        resp = requests.post(
            f"{target_url}/analyze",
            params={"include_images": "true"},
            headers={"ngrok-skip-browser-warning": "true"},
            files={"file": (file.filename or "oct_scan.png", content, file.content_type or "image/png")},
            timeout=120,
        )
        resp.raise_for_status()
        return resp.json()
    except requests.RequestException as exc:
        raise HTTPException(status_code=502, detail=f"OCT AI server error: {exc}")


@app.exception_handler(Exception)
async def global_error(req: Request, exc: Exception):
    print(f"❌ {req.url}: {exc}")
    return JSONResponse(
        content={"detail": str(exc)},
        status_code=500,
    )


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404:
        return not_found_response(request)
    return JSONResponse(
        {"detail": exc.detail},
        status_code=exc.status_code,
        headers=getattr(exc, "headers", None),
    )


# ── Hidden staff portal (doctor + pharmacy) & portal switcher routes ────────
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
STAFF_DIR = os.path.join(_ROOT, "staff_frontend")
PUBLIC_DIR = os.path.join(_ROOT, "frontend")
_PORTAL_ALIASES = {
    "": "admin.html",
    "admin": "admin.html",
    "doctor": "admin.html",
    "pharmacy": "pharmacy.html",
}


def _safe_file(base: str, rel: str):
    full = os.path.realpath(os.path.join(base, rel))
    root = os.path.realpath(base)
    if (full == root or full.startswith(root + os.sep)) and os.path.isfile(full):
        return full
    return None


@app.get("/switch/{role}")
async def switch_portal_from_root(role: str, request: Request):
    role_clean = role.strip().lower()
    if role_clean not in {"doctor", "patient", "pharmacy"}:
        return not_found_response(request)
    return RedirectResponse(f"/s/{PORTAL_KEY}/{role_clean}", status_code=307)


@app.get("/s/{key}")
async def portal_redirect(key: str, request: Request):
    if not portal_key_ok(key):
        return not_found_response(request)
    return RedirectResponse(f"/s/{key}/", status_code=307)


@app.get("/s/{key}/{path:path}")
async def portal_file(key: str, path: str, request: Request):
    if not portal_key_ok(key):
        return not_found_response(request)
    clean_path = path.strip("/")

    # Support /s/<key>/patient cleanly using patient.html if present, else index.html
    if clean_path == "patient":
        full = (
            _safe_file(PUBLIC_DIR, "patient.html")
            or _safe_file(STAFF_DIR, "patient.html")
            or _safe_file(PUBLIC_DIR, "index.html")
        )
    else:
        rel = _PORTAL_ALIASES.get(clean_path, clean_path)
        full = _safe_file(STAFF_DIR, rel) or _safe_file(PUBLIC_DIR, rel)

    if not full:
        return not_found_response(request)

    headers = {"Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex, nofollow"}
    if full.endswith((".html", ".js", ".json")):
        headers["Cache-Control"] = "no-store"
    return FileResponse(full, headers=headers)


# Serve the PUBLIC frontend from FastAPI (single deployment on Render)
frontend_path = PUBLIC_DIR
if os.path.exists(frontend_path):
    app.mount("/", StaticFiles(directory=frontend_path, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=PORT, reload=False)