from __future__ import annotations
from fastapi import APIRouter, HTTPException, Header
from typing import Optional
from config import ADMIN_PASSWORD
from models.database import list_reminders_for_patient, cancel_reminders_for_appointment
from models.reminder_engine import run_due_reminders

router = APIRouter(prefix="/reminders", tags=["Appointment Reminder Agent (A08)"])


def _check_password(x_admin_password: Optional[str]):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(401, "Incorrect admin password.")


@router.post("/run")
async def run(x_admin_password: Optional[str] = Header(None)):
    """Processes every reminder whose due_at has passed and attempts to
    send it (48h/24h/2h pre-visit + post-visit follow-up). Wire this to a
    scheduled job (Render Cron Job / GitHub Action, e.g. every 15 min) or
    trigger manually from the admin panel — it's idempotent."""
    _check_password(x_admin_password)
    return run_due_reminders()


@router.get("/{patient_id}")
async def list_for_patient(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return list_reminders_for_patient(patient_id)


@router.post("/appointment/{appointment_id}/cancel")
async def cancel_for_appointment(appointment_id: int, x_admin_password: Optional[str] = Header(None)):
    """Cancels all pending reminders for an appointment — call this when a
    patient reschedules or cancels their visit, so stale reminders for the
    old time don't fire."""
    _check_password(x_admin_password)
    cancel_reminders_for_appointment(appointment_id)
    return {"status": "cancelled"}
