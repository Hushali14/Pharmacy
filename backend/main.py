from __future__ import annotations
import os, sys
sys.path.insert(0, os.path.dirname(__file__))

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from models.database import init_db
from routers import patients, files, admin, voice as voice_router, auth as auth_router, exam as exam_router, papilledema as papilledema_router
from routers import insights as insights_router, reminders as reminders_router, handoff as handoff_router, assistant as assistant_router, context as context_router
from routers import orchestrator as orchestrator_router, medications as medications_router, referrals as referrals_router
from routers import care_gaps as care_gaps_router, accessibility as accessibility_router, receptionist as receptionist_router
from routers import coding as coding_router
from config import UPLOAD_FOLDER, PORT

app = FastAPI(
    title="NeuroVista AI",
    description="Neuro-Ophthalmology AI Platform — Dr. Trupti Kadam Lambat, NeuroVista Eye Care",
    version="2.0.0",
    docs_url="/api/docs",
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
async def startup():
    init_db()
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    print("🧠 NeuroVista AI v2.0 started")

app.include_router(patients.router, prefix="/api")
app.include_router(files.router,    prefix="/api")
app.include_router(admin.router,    prefix="/api")
app.include_router(voice_router.router, prefix="/api")
app.include_router(auth_router.router, prefix="/api")
app.include_router(exam_router.router, prefix="/api")
app.include_router(papilledema_router.router, prefix="/api")
app.include_router(insights_router.router, prefix="/api")    # A10 Clinical Insights + A15 Result Insights
app.include_router(reminders_router.router, prefix="/api")   # A08 Appointment Reminder Agent
app.include_router(handoff_router.router, prefix="/api")     # A42 Human Handoff Coordinator
app.include_router(assistant_router.router, prefix="/api")   # A13 Clinical Assistant Agent
app.include_router(context_router.router, prefix="/api")     # A41 Context Manager Agent + Family Sharing + A06 Family Navigator
app.include_router(orchestrator_router.router, prefix="/api")   # A39 Master Orchestrator + A40 Health Monitor + A41 Context API
app.include_router(medications_router.router, prefix="/api")    # A04 Medication Reminder Agent
app.include_router(referrals_router.router, prefix="/api")      # A11 Referral Drafting Agent
app.include_router(care_gaps_router.router, prefix="/api")      # A12 Care Gap Agent
app.include_router(accessibility_router.router, prefix="/api")  # A07 Accessibility Agent
app.include_router(receptionist_router.router, prefix="/api")   # A01 Receptionist Agent
app.include_router(coding_router.router, prefix="/api")         # A16 Clinical Coding Agent

@app.get("/api/health", tags=["System"])
async def health():
    return {"status": "ok", "service": "NeuroVista AI", "version": "2.0.0",
            "clinic": "NeuroVista Eye Care"}

@app.exception_handler(Exception)
async def global_error(req: Request, exc: Exception):
    print(f"❌ {req.url}: {exc}")
    return JSONResponse(500, {"detail": str(exc)})

# Serve frontend from FastAPI (single deployment on Render)
frontend_path = os.path.join(os.path.dirname(__file__), "..", "frontend")
if os.path.exists(frontend_path):
    app.mount("/", StaticFiles(directory=frontend_path, html=True), name="frontend")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=PORT, reload=True)
