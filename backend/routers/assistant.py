from __future__ import annotations
from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import Optional
from config import ADMIN_PASSWORD
from models.database import create_doctor_task, list_doctor_tasks, complete_doctor_task
from models.clinical_assistant import suggest_prescription_template, list_known_templates

router = APIRouter(prefix="/assistant", tags=["Clinical Assistant Agent (A13)"])


def _check_password(x_admin_password: Optional[str]):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(401, "Incorrect admin password.")


# ── Prescription template suggestion ────────────────────────────────────────

class DiagnosisQuery(BaseModel):
    diagnosis_text: str


@router.post("/prescription-template")
async def prescription_template(data: DiagnosisQuery, x_admin_password: Optional[str] = Header(None)):
    """Given a free-text diagnosis (e.g. from the Clinical Scribe's captured
    'Diagnosis' field), returns a matching starter management/prescription
    template for the doctor to edit and approve — never auto-finalised."""
    _check_password(x_admin_password)
    match = suggest_prescription_template(data.diagnosis_text)
    return {"template": match, "known_diagnoses": list_known_templates()}


# ── Doctor follow-up / task reminders ───────────────────────────────────────

class TaskCreate(BaseModel):
    title: str
    patient_id: Optional[int] = None
    detail: str = ""
    due_date: Optional[str] = None   # 'YYYY-MM-DD'


@router.post("/tasks")
async def create_task(data: TaskCreate, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    tid = create_doctor_task(data.title, data.patient_id, data.detail, data.due_date)
    return {"task_id": tid}


@router.get("/tasks")
async def get_tasks(status: str = "open", x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return list_doctor_tasks(status)


@router.post("/tasks/{task_id}/complete")
async def finish_task(task_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    complete_doctor_task(task_id)
    return {"status": "done"}
