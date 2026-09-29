from __future__ import annotations
from fastapi import APIRouter, HTTPException, Header, UploadFile, File, Form
from typing import Optional
from config import ADMIN_PASSWORD
from models.database import save_exam_finding, get_patient
from models.papilledema_model import predict_papilledema, CLASS_0, CLASS_1, RISK_LEVEL

router = APIRouter(prefix="/papilledema", tags=["Papilledema Detection"])
ALLOWED_IMG_EXT = {".jpg", ".jpeg", ".png"}


def _check_password(x_admin_password: Optional[str]):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(401, "Incorrect admin password.")


@router.get("/info")
async def model_info(x_admin_password: Optional[str] = Header(None)):
    """Model card for the sidebar — real details only, no fabricated
    accuracy numbers. If/when real validation metrics exist for this model,
    add them here."""
    _check_password(x_admin_password)
    return {
        "name": "NeuroVista Papilledema Detector",
        "version": "v1 · EfficientNetB3",
        "architecture": "EfficientNetB3 (transfer learning)",
        "input_size": "240×240",
        "classes": [
            {"name": CLASS_0, "risk": RISK_LEVEL[CLASS_0]},
            {"name": CLASS_1, "risk": RISK_LEVEL[CLASS_1]},
        ],
    }


@router.post("/predict")
async def predict(
    file: UploadFile = File(...),
    patient_id: Optional[int] = Form(None),
    eye: Optional[str] = Form(None),   # "right", "left", or None/omitted
    x_admin_password: Optional[str] = Header(None),
):
    """Runs the trained model on an uploaded fundus/optic-disc photo. If a
    patient_id is given, the result is also saved into that patient's exam
    findings (so it shows up in the exam record and PDF report) under
    'Papilledema Screening (AI)'."""
    _check_password(x_admin_password)

    ext = ("." + (file.filename or "").rsplit(".", 1)[-1]).lower() if "." in (file.filename or "") else ""
    if ext not in ALLOWED_IMG_EXT:
        raise HTTPException(400, f"File type '{ext}' not allowed — use JPG or PNG")

    image_bytes = await file.read()
    try:
        result = predict_papilledema(image_bytes)
    except Exception as e:
        print(f"❌ Papilledema prediction error: {e}")
        raise HTTPException(500, "Could not run the model on this image — is it a valid photo?")

    if patient_id:
        if not get_patient(patient_id):
            raise HTTPException(404, "Patient not found")
        value = f"{result['label']} ({result['confidence_pct']}% confidence)"
        if eye == "left":
            right_value, left_value = "", value
        elif eye == "right":
            right_value, left_value = value, ""
        else:
            right_value, left_value = f"{value} — eye not specified", ""
        save_exam_finding(patient_id, "Papilledema Screening (AI)", right_value, left_value, source="ai_screening")

    return result
