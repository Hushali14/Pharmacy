from __future__ import annotations
from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import Optional
from config import ADMIN_PASSWORD
from models.database import (create_escalation, list_escalations,
                              update_escalation_status, get_patient)
from models import notify

router = APIRouter(prefix="/handoff", tags=["Human Handoff Coordinator (A42)"])


def _check_password(x_admin_password: Optional[str]):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(401, "Incorrect admin password.")


VALID_TIERS = {"soft", "urgent", "emergency"}


class EscalationCreate(BaseModel):
    tier: str                    # 'soft' | 'urgent' | 'emergency'
    source_agent: str            # which agent raised it, e.g. 'symptom_checker'
    reason: str
    patient_id: Optional[int] = None
    context: Optional[str] = None


@router.post("")
async def raise_escalation(data: EscalationCreate):
    """Any agent in the platform can call this to hand off to a human.
    Three tiers per CareFlow spec: 'soft' queues for the next available
    staff member (no interrupt); 'urgent' notifies the on-duty doctor;
    'emergency' alerts staff immediately. Intentionally open (no admin
    password) — patient-facing agents (e.g. Symptom Checker) must be able
    to escalate on the patient's behalf without staff credentials."""
    if data.tier not in VALID_TIERS:
        raise HTTPException(400, f"tier must be one of {sorted(VALID_TIERS)}")

    patient_name = ""
    if data.patient_id:
        p = get_patient(data.patient_id)
        patient_name = p.get("child_name", "") if p else ""

    eid = create_escalation(data.tier, data.source_agent, data.reason,
                            data.patient_id, data.context)
    notify.send_escalation_alert(data.reason, data.tier, patient_name)
    return {"escalation_id": eid, "tier": data.tier, "status": "open"}


@router.get("")
async def list_all(status: Optional[str] = None, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return list_escalations(status)


@router.post("/{escalation_id}/acknowledge")
async def acknowledge(escalation_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    update_escalation_status(escalation_id, "acknowledged")
    return {"status": "acknowledged"}


@router.post("/{escalation_id}/resolve")
async def resolve(escalation_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    update_escalation_status(escalation_id, "resolved")
    return {"status": "resolved"}
