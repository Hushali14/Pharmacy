from __future__ import annotations
from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import Optional
from config import ADMIN_PASSWORD
from models.database import get_patient
from models import medication_agent

router = APIRouter(prefix="/medications", tags=["Medication Reminder Agent (A04)"])


def _check_password(x_admin_password: Optional[str]):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(401, "Incorrect admin password.")


class PrescribeMedication(BaseModel):
    patient_id: int
    drug_name: str
    dosage: str = ""
    frequency: str
    times_per_day: int = 1
    start_date: str
    end_date: Optional[str] = None
    instructions: str = ""


@router.post("")
async def prescribe(data: PrescribeMedication, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    if not get_patient(data.patient_id):
        raise HTTPException(404, "Patient not found")
    return medication_agent.prescribe_medication(
        data.patient_id, data.drug_name, data.dosage, data.frequency,
        data.times_per_day, data.start_date, data.end_date, data.instructions)


@router.get("/{patient_id}")
async def list_medications(patient_id: int, active_only: bool = True,
                           x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return {"medications": medication_agent.list_medications(patient_id, active_only)}


@router.post("/{medication_id}/stop")
async def stop(medication_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return medication_agent.stop_medication(medication_id)


@router.post("/run-due-reminders")
async def run_due(x_admin_password: Optional[str] = Header(None)):
    """Call on a schedule (Render Cron / GitHub Action), same pattern as
    /api/reminders/run-due for appointments."""
    _check_password(x_admin_password)
    return medication_agent.run_due_medication_reminders()


@router.post("/reminders/{reminder_id}/confirm")
async def confirm_dose(reminder_id: int):
    """Deliberately NOT admin-gated — the guardian confirms a dose from
    their own app/link, same open-access pattern as A42's escalation raise."""
    return medication_agent.confirm_dose_taken(reminder_id)


@router.get("/{patient_id}/missed-doses")
async def missed_doses(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    result = medication_agent.check_missed_doses(patient_id)
    if result["escalate"]:
        from models.orchestrator import handle_event
        await handle_event("missed_doses_detected", patient_id, {"missed_count": result["missed_count"]})
    return result
