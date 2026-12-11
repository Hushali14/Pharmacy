from __future__ import annotations
import os, uuid
import hmac
from fastapi import APIRouter, HTTPException, Header, Request, UploadFile, File, Form
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel
from typing import Optional
from PIL import Image
from config import UPLOAD_FOLDER, staff_env_credentials
from models.auth_security import (
    has_validated_staff_role, new_auth_session, verify_password,
)
from models.database import (get_all_patients, get_full_record, get_patient, save_file,
                              update_patient, save_history_field, save_symptom_field,
                              save_appointment_field, get_video_sessions,
                              schedule_video_session, get_staff_account,
                              get_exam_findings, get_gaze_photos, get_medications, get_patient_files,
                              get_patient_file_by_id)
from staff_portal import (check_login_throttle, clear_login_failures,
                          record_login_failure, require_portal_key)
from models.pdf_reports import generate_registration_pdf, generate_appointment_pdf

router = APIRouter(prefix="/admin", tags=["Admin"])

ALLOWED_REPORT_EXT = {".pdf", ".jpg", ".jpeg", ".png", ".docx"}
ALLOWED_OCT_EXT = {".jpg", ".jpeg", ".png"}
MAX_OCT_IMAGE_BYTES = 20 * 1024 * 1024
MAX_OCT_IMAGE_PIXELS = 40_000_000


def _check_password(x_admin_password: Optional[str]):
    """Checks the server-side admin credential for protected panel requests."""
    if has_validated_staff_role("admin"):
        return
    account = get_staff_account("admin")
    if not account or not account.get("setup_done"):
        raise HTTPException(status_code=503, detail="Admin login is not configured.")
    if not x_admin_password or not verify_password(x_admin_password, account["password_hash"]):
        raise HTTPException(status_code=401, detail="Incorrect admin password.")


class LoginCheck(BaseModel):
    username: str
    password: str

class VideoSchedule(BaseModel):
    patient_id: int
    requested_at: str


@router.post("/login")
async def login(data: LoginCheck, request: Request):
    """Validates staff credentials before the browser opens the admin panel."""
    require_portal_key(request)
    check_login_throttle(request, "admin")
    account = get_staff_account("admin")
    env_username, env_password = staff_env_credentials("admin")
    account_ready = bool(account and account.get("setup_done"))
    env_ready = bool(env_username and env_password)
    if not account_ready and not env_ready:
        raise HTTPException(status_code=503, detail="Doctor account is not set up yet. Complete first-time setup.")
    account_matches = bool(
        account_ready
        and data.username.strip().casefold() == account["username"].strip().casefold()
        and verify_password(data.password, account["password_hash"])
    )
    env_matches = bool(
        env_ready
        and hmac.compare_digest(
            data.username.strip().casefold().encode("utf-8"),
            env_username.strip().casefold().encode("utf-8"),
        )
        and hmac.compare_digest(data.password.encode("utf-8"), env_password.encode("utf-8"))
    )
    valid_credentials = account_matches or env_matches
    if not valid_credentials:
        record_login_failure(request, "admin")
        raise HTTPException(status_code=401, detail="Incorrect username or password.")
    clear_login_failures(request, "admin")
    session = new_auth_session("admin", "admin")
    username = account["username"] if account_matches else env_username
    return {
        "ok": True, "role": "admin", "username": username,
        "token": session["token"], "expires_at": session["expires_at"],
    }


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


@router.post("/patients/{patient_id}/oct")
async def upload_oct_image(
    patient_id: int,
    file: UploadFile = File(...),
    x_admin_password: Optional[str] = Header(None),
):
    _check_password(x_admin_password)
    if not get_patient(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in ALLOWED_OCT_EXT:
        raise HTTPException(status_code=400, detail="OCT images must be JPG or PNG")

    image_bytes = await file.read(MAX_OCT_IMAGE_BYTES + 1)
    if len(image_bytes) > MAX_OCT_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="OCT image must be 20 MB or smaller")
    try:
        from io import BytesIO
        with Image.open(BytesIO(image_bytes)) as image:
            expected_format = "PNG" if ext == ".png" else "JPEG"
            if image.format != expected_format or image.width * image.height > MAX_OCT_IMAGE_PIXELS:
                raise ValueError("Unsupported image format or dimensions")
            image.verify()
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(status_code=400, detail="Uploaded file is not a valid image") from exc

    folder = os.path.join(UPLOAD_FOLDER, str(patient_id), "oct")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"{uuid.uuid4().hex}{ext}")
    with open(path, "wb") as image_file:
        image_file.write(image_bytes)
    file_id = save_file(patient_id, file.filename or f"oct{ext}", path, "oct_image")
    return {"message": "OCT image uploaded", "file_id": file_id, "original_name": file.filename}


@router.get("/patients/{patient_id}/oct/{file_id}")
async def get_oct_image(
    patient_id: int,
    file_id: int,
    inline: bool = False,
    x_admin_password: Optional[str] = Header(None),
):
    _check_password(x_admin_password)
    image = get_patient_file_by_id(file_id)
    if (not image or image.get("patient_id") != patient_id
            or image.get("file_type") != "oct_image"
            or not os.path.isfile(image.get("file_path", ""))):
        raise HTTPException(status_code=404, detail="OCT image not found")
    ext = os.path.splitext(image["file_path"])[1].lower()
    media_type = "image/png" if ext == ".png" else "image/jpeg"
    return FileResponse(
        image["file_path"],
        media_type=media_type,
        filename=f"oct_{patient_id}_{file_id}{ext}",
        content_disposition_type="inline" if inline else "attachment",
    )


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


@router.post("/patients/{patient_id}/report/checkup")
async def create_checkup_report(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    """Generate and save one combined clinical report for the completed checkup."""
    _check_password(x_admin_password)
    patient = get_patient(patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")

    from models.pdf_reports import generate_checkup_report_pdf

    photo_dir = os.path.join(UPLOAD_FOLDER, str(patient_id), "gaze")
    oct_images = [
        file for file in get_patient_files(patient_id)
        if file.get("file_type") == "oct_image"
    ]
    pdf_bytes = generate_checkup_report_pdf(
        patient,
        get_exam_findings(patient_id),
        get_gaze_photos(patient_id),
        photo_dir,
        get_medications(patient_id, active_only=False),
        oct_images,
    )
    report_dir = os.path.join(UPLOAD_FOLDER, str(patient_id), "checkup_report")
    os.makedirs(report_dir, exist_ok=True)
    file_name = f"checkup_report_{patient_id}_{uuid.uuid4().hex[:8]}.pdf"
    file_path = os.path.join(report_dir, file_name)
    with open(file_path, "wb") as report_file:
        report_file.write(pdf_bytes)
    file_id = save_file(patient_id, file_name, file_path, "checkup_report")
    return {"file_id": file_id, "file_name": file_name}


@router.get("/patients/{patient_id}/report/checkup/{file_id}")
async def get_checkup_report(
    patient_id: int,
    file_id: int,
    inline: bool = False,
    x_admin_password: Optional[str] = Header(None),
):
    """Serve a generated full checkup report for viewing or downloading."""
    _check_password(x_admin_password)
    report = get_patient_file_by_id(file_id)
    if (not report or report.get("patient_id") != patient_id
            or report.get("file_type") != "checkup_report"
            or not os.path.isfile(report.get("file_path", ""))):
        raise HTTPException(status_code=404, detail="Checkup report not found")
    with open(report["file_path"], "rb") as report_file:
        pdf_bytes = report_file.read()
    disposition = "inline" if inline else "attachment"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'{disposition}; filename="{report["file_name"]}"'},
    )
