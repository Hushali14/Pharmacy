from __future__ import annotations
from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import Optional
from config import ADMIN_PASSWORD
from models.database import get_patient
from models import referral_agent

router = APIRouter(prefix="/referrals", tags=["Referral Drafting Agent (A11)"])


def _check_password(x_admin_password: Optional[str]):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(401, "Incorrect admin password.")


class DraftReferral(BaseModel):
    patient_id: int
    specialist_type: str
    reason: str


class ApproveReferral(BaseModel):
    edited_letter: Optional[str] = None


@router.post("")
async def draft(data: DraftReferral, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    if not get_patient(data.patient_id):
        raise HTTPException(404, "Patient not found")
    return await referral_agent.draft_referral(data.patient_id, data.specialist_type, data.reason)


@router.get("")
async def list_all(patient_id: Optional[int] = None, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return {"referrals": referral_agent.list_referrals(patient_id)}


@router.post("/{referral_id}/approve")
async def approve(referral_id: int, data: ApproveReferral, x_admin_password: Optional[str] = Header(None)):
    """Doctor review gate — a referral is never 'sent' by the AI itself,
    only marked approved here once a human has read and, if needed, edited it."""
    _check_password(x_admin_password)
    return referral_agent.approve_referral(referral_id, data.edited_letter)
