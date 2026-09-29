from __future__ import annotations
import os, uuid
from fastapi import APIRouter, HTTPException, Header, UploadFile, File, Form
from fastapi.responses import Response
from pydantic import BaseModel
from typing import Optional
from config import ADMIN_PASSWORD, ADMIN_USERNAME, UPLOAD_FOLDER
from models.database import (get_all_patients, get_full_record, get_patient, save_file,
                              update_patient, save_history_field, save_symptom_field,
                              save_appointment_field, get_video_sessions,
                              schedule_video_session)
from models.pdf_reports import generate_registration_pdf, generate_appointment_pdf

router = APIRouter(prefix="/admin", tags=["Admin"])

ALLOWED_REPORT_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".docx"}


def _check_password(x_admin_password: Optional[str]):
    """Simple shared-password gate for the doctor's admin panel — no
    per-user accounts, just one password stored in .env. Deliberately
    lightweight: this is a clinic-internal tool, not a public-facing login."""
    if not ADMIN_PASSWORD:
        raise HTTPException(status_code=503, detail="Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(status_code=401, detail="Incorrect admin password.")


class LoginCheck(BaseModel):
    username: str
    password: str

class VideoSchedule(BaseModel):
    patient_id: int
    requested_at: str


@router.post("/login")
async def login(data: LoginCheck):
    """Validates username + password so the frontend can show a clear
    success/failure message before storing the password for subsequent
    requests. Username is a single configured value (ADMIN_USERNAME in
    .env) — this is still a one-doctor clinic tool, not multi-account."""
    if data.username.strip().lower() != ADMIN_USERNAME.strip().lower():
        raise HTTPException(status_code=401, detail="Incorrect username or password.")
    _check_password(data.password)
    return {"ok": True}


@router.get("/stats")
async def stats(x_admin_password: Optional[str] = Header(None)):
    """Quick counts for the admin dashboard — total patients registered,
    and how many were registered today (a simple stand-in for a
    'new registrations' notification badge)."""
    _check_password(x_admin_password)
    from datetime import date
    patients = get_all_patients()
    today = date.today().isoformat()
    today_count = sum(1 for p in patients if str(p.get("created_at", "")).startswith(today))
    return {"total_patients": len(patients), "today_registrations": today_count}

@router.get("/video-sessions")
async def video_sessions(x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return get_video_sessions()

@router.post("/video-sessions")
async def create_video_session(data: VideoSchedule, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    if not get_patient(data.patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    try:
        return schedule_video_session(data.patient_id, data.requested_at)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/patients")
async def list_patients(x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return get_all_patients()


@router.get("/patients/{patient_id}")
async def patient_full_record(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    record = get_full_record(patient_id)
    if not record:
        raise HTTPException(status_code=404, detail="Patient not found")
    return record


class PatientEdit(BaseModel):
    child_name: Optional[str] = None
    child_dob: Optional[str] = None       # 'YYYY-MM-DD' — age is recomputed from this
    child_sex: Optional[str] = None
    guardian_name: Optional[str] = None
    guardian_relation: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    aadhaar_number: Optional[str] = None


@router.put("/patients/{patient_id}")
async def edit_patient(patient_id: int, data: PatientEdit, x_admin_password: Optional[str] = Header(None)):
    """Lets the doctor correct registration info a patient mistyped during
    the chat (name, DOB, phone, etc.) — only the fields actually sent are
    changed, everything else is left untouched."""
    _check_password(x_admin_password)
    if not get_patient(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    update_patient(patient_id, data.model_dump(exclude_unset=True))
    return {"ok": True, "patient": get_patient(patient_id)}


class FieldEdit(BaseModel):
    field: str
    value: str


@router.put("/patients/{patient_id}/history")
async def edit_history_field(patient_id: int, data: FieldEdit, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    if not get_patient(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    try:
        save_history_field(patient_id, data.field, data.value)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.put("/patients/{patient_id}/symptoms")
async def edit_symptom_field(patient_id: int, data: FieldEdit, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    if not get_patient(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    try:
        save_symptom_field(patient_id, data.field, data.value)
    except ValueError as e:
        raise HTTPException(400, str(e))

    # A39 Master Orchestrator: every symptom save runs A03 triage
    # automatically — no one needs to remember to click a "check urgency"
    # button. An urgent/emergency result auto-raises an A42 handoff.
    from models.orchestrator import handle_event
    orchestration = await handle_event("symptom_submitted", patient_id, {"free_text": str(data.value)})
    return {"ok": True, "orchestration": orchestration}


@router.put("/patients/{patient_id}/appointment")
async def edit_appointment_field(patient_id: int, data: FieldEdit, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    if not get_patient(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    try:
        save_appointment_field(patient_id, data.field, data.value)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.post("/patients/{patient_id}/report")
async def upload_doctor_report(
    patient_id: int,
    file: UploadFile = File(...),
    x_admin_password: Optional[str] = Header(None),
):
    _check_password(x_admin_password)
    if not get_patient(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_REPORT_EXT:
        raise HTTPException(status_code=400, detail=f"File type '{ext}' not allowed")
    folder = os.path.join(UPLOAD_FOLDER, str(patient_id), "doctor_report")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{uuid.uuid4().hex}{ext}")
    with open(path, "wb") as f:
        f.write(await file.read())
    save_file(patient_id, file.filename, path, "doctor_report")
    return {"message": "Report uploaded", "original_name": file.filename}


@router.get("/patients/{patient_id}/report/registration")
async def admin_registration_pdf(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    patient = get_patient(patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    from models.database import get_consent
    pdf_bytes = generate_registration_pdf(patient, get_consent(patient_id))
    return Response(content=pdf_bytes, media_type="application/pdf",
                     headers={"Content-Disposition": f'inline; filename="registration_{patient_id}.pdf"'})


@router.get("/patients/{patient_id}/report/exam")
async def admin_exam_pdf(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    """Motor/Strabismus exam report — pulls findings captured via the
    separate doctor-exam tool (looked up purely by patient ID) and renders
    them as a PDF, downloadable from this same admin panel."""
    _check_password(x_admin_password)
    patient = get_patient(patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    from models.database import get_exam_findings
    from models.pdf_reports import generate_exam_report_pdf
    pdf_bytes = generate_exam_report_pdf(patient, get_exam_findings(patient_id))
    return Response(content=pdf_bytes, media_type="application/pdf",
                     headers={"Content-Disposition": f'inline; filename="exam_report_{patient_id}.pdf"'})


@router.get("/patients/{patient_id}/report/gaze")
async def admin_gaze_pdf(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    """9-gaze photo grid as a PDF."""
    _check_password(x_admin_password)
    patient = get_patient(patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    import os
    from models.database import get_gaze_photos
    from models.pdf_reports import generate_gaze_grid_pdf
    photo_dir = os.path.join(UPLOAD_FOLDER, str(patient_id), "gaze")
    pdf_bytes = generate_gaze_grid_pdf(patient, get_gaze_photos(patient_id), photo_dir)
    return Response(content=pdf_bytes, media_type="application/pdf",
                     headers={"Content-Disposition": f'inline; filename="gaze_grid_{patient_id}.pdf"'})
