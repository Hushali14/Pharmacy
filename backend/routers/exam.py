from __future__ import annotations
import os, uuid
from fastapi import APIRouter, HTTPException, Header, UploadFile, File, Form
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import Optional
from config import ADMIN_PASSWORD, UPLOAD_FOLDER
from models.database import (save_exam_finding, get_exam_findings, get_patient,
                              save_gaze_photo, get_gaze_photos, delete_gaze_photo,
                              set_gaze_photo_crop, save_file)
from models.exam_parser import parse_exam_note
from models.gaze_classifier import classify_gaze_photo, VALID_POSITIONS
from models.pdf_reports import generate_device_reading_pdf

router = APIRouter(prefix="/exam", tags=["Doctor Exam"])
ALLOWED_IMG_EXT = {".jpg", ".jpeg", ".png"}


def _check_password(x_admin_password: Optional[str]):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(401, "Incorrect admin password.")


class VoiceNote(BaseModel):
    patient_id: int
    transcript: str


class ManualEntry(BaseModel):
    patient_id: int
    field_name: str
    right_value: str = ""
    left_value: str = ""


@router.post("/voice-note")
async def voice_note(data: VoiceNote, x_admin_password: Optional[str] = Header(None)):
    """Doctor speaks a finding naturally (e.g. 'left ka vision 6/9 right ka
    6/6') — this parses it into structured right/left-eye values and saves
    them, returning a short friendly confirmation to speak back to the
    doctor so they can keep examining hands-free."""
    _check_password(x_admin_password)
    if not data.transcript.strip():
        raise HTTPException(400, "transcript is required")

    patient = get_patient(data.patient_id)
    context = f"Patient: {patient.get('child_name','')}, age {patient.get('child_age_years','?')}" if patient else ""

    result = await parse_exam_note(data.transcript, context)
    for f in result.get("findings", []):
        field = (f.get("field") or "").strip()
        if not field:
            continue
        save_exam_finding(data.patient_id, field, f.get("right", ""), f.get("left", ""), source="voice")

    # A39 Master Orchestrator: every exam save auto-runs A15 (abnormal
    # result check + doctor notification) and A12 (care gap scan) —
    # nothing further for the doctor to click.
    from models.orchestrator import handle_event
    orchestration = await handle_event("exam_completed", data.patient_id)

    return {
        "confirmation": result.get("confirmation", "Note kar liya."),
        "findings": result.get("findings", []),
        "all_findings": get_exam_findings(data.patient_id),
        "orchestration": orchestration,
    }


@router.post("/manual")
async def manual_entry(data: ManualEntry, x_admin_password: Optional[str] = Header(None)):
    """Direct typed entry — same storage as voice, just skips the LLM parse."""
    _check_password(x_admin_password)
    if not data.field_name.strip():
        raise HTTPException(400, "field_name is required")
    save_exam_finding(data.patient_id, data.field_name.strip(), data.right_value, data.left_value, source="manual")
    from models.orchestrator import handle_event
    orchestration = await handle_event("exam_completed", data.patient_id)
    return {"ok": True, "all_findings": get_exam_findings(data.patient_id), "orchestration": orchestration}


class DeviceReading(BaseModel):
    field_name: str
    right_value: str = ""
    left_value: str = ""


class DeviceReport(BaseModel):
    patient_id: int
    device_name: str = ""
    readings: list[DeviceReading]


@router.post("/device-report")
async def generate_device_report(data: DeviceReport, x_admin_password: Optional[str] = Header(None)):
    """Bluetooth/WiFi Device Connectivity (Settings tab) calls this after
    the doctor has reviewed and confirmed one or more device readings.
    Does two things: (1) saves each reading as a normal exam finding, same
    as /manual, so Result Insights (A15) can flag it; (2) generates a PDF
    report and stores it in patient_files, so it shows up in that
    patient's Reports and is downloadable later — not just live in the
    findings table."""
    _check_password(x_admin_password)
    patient = get_patient(data.patient_id)
    if not patient:
        raise HTTPException(404, "Patient not found.")
    if not data.readings:
        raise HTTPException(400, "At least one reading is required.")

    for r in data.readings:
        if not r.field_name.strip():
            continue
        save_exam_finding(data.patient_id, r.field_name.strip(), r.right_value, r.left_value,
                          source="device")

    from models.orchestrator import handle_event
    orchestration = await handle_event("exam_completed", data.patient_id)

    pdf_bytes = generate_device_reading_pdf(
        patient, [r.dict() for r in data.readings], data.device_name)

    folder = os.path.join(UPLOAD_FOLDER, str(data.patient_id), "device_report")
    os.makedirs(folder, exist_ok=True)
    file_name = f"device_report_{uuid.uuid4().hex[:8]}.pdf"
    path = os.path.join(folder, file_name)
    with open(path, "wb") as f:
        f.write(pdf_bytes)

    file_id = save_file(data.patient_id, file_name, path, "device_report")
    return {
        "ok": True,
        "file_id": file_id,
        "download_url": f"/api/files/{file_id}/download",
        "all_findings": get_exam_findings(data.patient_id),
        "orchestration": orchestration,
    }


@router.get("/{patient_id}")
async def list_findings(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return {"findings": get_exam_findings(patient_id)}


# ── 9-Gaze photo grid ───────────────────────────────────────────────────────

def _gaze_dir(patient_id: int) -> str:
    d = os.path.join(UPLOAD_FOLDER, str(patient_id), "gaze")
    os.makedirs(d, exist_ok=True)
    return d


@router.post("/gaze-photo")
async def upload_gaze_photo(patient_id: int = Form(...), file: UploadFile = File(...),
                             position: Optional[str] = Form(None),
                             x_admin_password: Optional[str] = Header(None)):
    """Doctor uploads/captures a 9-gaze photo two ways:
    - No `position` given: any-order upload — the AI (currently Groq's
      vision model, swappable later for a custom-trained model — see
      models/gaze_classifier.py) predicts which of the 9 gaze directions
      the photo shows, and it's auto-slotted there.
    - `position` given: the doctor tapped a specific grid cell directly —
      skip AI entirely and place the photo exactly where they chose. This
      is also the fallback path when AI classification is unavailable."""
    _check_password(x_admin_password)
    if not get_patient(patient_id):
        raise HTTPException(404, "Patient not found")

    ext = os.path.splitext(file.filename or "")[1].lower() or ".jpg"
    if ext not in ALLOWED_IMG_EXT:
        raise HTTPException(400, f"File type '{ext}' not allowed — use JPG or PNG")

    image_bytes = await file.read()

    if position:
        if position not in VALID_POSITIONS:
            raise HTTPException(400, "Invalid position")
        confidence = "manual"
    else:
        mime = "image/png" if ext == ".png" else "image/jpeg"
        result = await classify_gaze_photo(image_bytes, mime)
        position = result["position"]
        confidence = result["confidence"]

    filename = f"{position}{ext}"
    path = os.path.join(_gaze_dir(patient_id), filename)
    with open(path, "wb") as f:
        f.write(image_bytes)

    save_gaze_photo(patient_id, position, filename, confidence)
    return {"position": position, "confidence": confidence, "photos": get_gaze_photos(patient_id)}


class GazeCrop(BaseModel):
    patient_id: int
    position: str
    crop_y: float   # 0.0 (top) – 1.0 (bottom)


@router.post("/gaze-photo/crop")
async def update_gaze_photo_crop(data: GazeCrop, x_admin_password: Optional[str] = Header(None)):
    """Doctor tapped a point on the photo to recenter the crop (e.g. the
    automatic bias missed the eyes) — updates just the crop position,
    no re-upload needed. Affects both the on-screen grid and the PDF export."""
    _check_password(x_admin_password)
    if data.position not in VALID_POSITIONS:
        raise HTTPException(400, "Invalid position")
    crop_y = max(0.0, min(1.0, data.crop_y))
    photos = {p["position"]: p for p in get_gaze_photos(data.patient_id)}
    if data.position not in photos:
        raise HTTPException(404, "No photo at that position")
    set_gaze_photo_crop(data.patient_id, data.position, crop_y)
    return {"ok": True, "photos": get_gaze_photos(data.patient_id)}


class GazeReassign(BaseModel):
    patient_id: int
    from_position: str
    to_position: str


@router.post("/gaze-photo/reassign")
async def reassign_gaze_photo(data: GazeReassign, x_admin_password: Optional[str] = Header(None)):
    """Manual override — if the AI puts a photo in the wrong cell, the
    doctor can move it to the correct one instead of re-uploading."""
    _check_password(x_admin_password)
    if data.to_position not in VALID_POSITIONS:
        raise HTTPException(400, "Invalid target position")

    photos = {p["position"]: p for p in get_gaze_photos(data.patient_id)}
    src = photos.get(data.from_position)
    if not src:
        raise HTTPException(404, "No photo at that position")

    old_path = os.path.join(_gaze_dir(data.patient_id), src["filename"])
    ext = os.path.splitext(src["filename"])[1]
    new_filename = f"{data.to_position}{ext}"
    new_path = os.path.join(_gaze_dir(data.patient_id), new_filename)
    if os.path.exists(old_path):
        os.replace(old_path, new_path)

    save_gaze_photo(data.patient_id, data.to_position, new_filename, "manual", src.get("crop_y", 0.3))
    delete_gaze_photo(data.patient_id, data.from_position)
    return {"ok": True, "photos": get_gaze_photos(data.patient_id)}


@router.get("/gaze-photos/{patient_id}")
async def list_gaze_photos(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return {"photos": get_gaze_photos(patient_id)}


@router.get("/gaze-photo-file/{patient_id}/{position}")
async def get_gaze_photo_file(patient_id: int, position: str, password: Optional[str] = None):
    """Serves the actual image file. Takes the password as a query param
    (not a header) since this URL is used directly as an <img src>, which
    can't attach custom headers."""
    _check_password(password)
    photos = {p["position"]: p for p in get_gaze_photos(patient_id)}
    photo = photos.get(position)
    if not photo:
        raise HTTPException(404, "No photo at that position")
    path = os.path.join(_gaze_dir(patient_id), photo["filename"])
    if not os.path.exists(path):
        raise HTTPException(404, "Photo file missing on disk")
    return FileResponse(path)


# ── A09: Clinical Scribe Agent — COMPLETING A PARTIAL AGENT ─────────────────
# The endpoints above already turn dictation into structured exam_findings.
# These two add CareFlow's actual A09 deliverable: a SOAP-formatted draft
# note assembled from everything on file, gated behind doctor approval.

@router.post("/{patient_id}/soap-note")
async def generate_soap(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    if not get_patient(patient_id):
        raise HTTPException(404, "Patient not found")
    from models.scribe_agent import generate_soap_note
    return await generate_soap_note(patient_id)


@router.get("/{patient_id}/soap-notes")
async def list_soap(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    from models.database import get_soap_notes
    return {"soap_notes": get_soap_notes(patient_id)}


@router.post("/soap-note/{note_id}/approve")
async def approve_soap(note_id: int, x_admin_password: Optional[str] = Header(None)):
    """The human-in-the-loop gate — an AI-drafted note only becomes part of
    the official record once the doctor approves it here."""
    _check_password(x_admin_password)
    from models.database import approve_soap_note
    approve_soap_note(note_id)
    return {"note_id": note_id, "status": "approved"}
