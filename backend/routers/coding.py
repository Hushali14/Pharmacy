from __future__ import annotations
from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import Optional
from config import ADMIN_PASSWORD
from models.database import get_patient
from models import coding_agent

router = APIRouter(prefix="/coding", tags=["Clinical Coding Agent (A16)"])


def _check_password(x_admin_password: Optional[str]):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(401, "Incorrect admin password.")


class SuggestCodes(BaseModel):
    patient_id: int
    diagnosis_text: str


@router.post("/suggest")
async def suggest(data: SuggestCodes, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    if not get_patient(data.patient_id):
        raise HTTPException(404, "Patient not found")
    return coding_agent.suggest_codes(data.patient_id, data.diagnosis_text)


@router.get("/{patient_id}")
async def list_suggestions(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return {"suggestions": coding_agent.list_suggestions(patient_id)}


@router.post("/{suggestion_id}/approve")
async def approve(suggestion_id: int, x_admin_password: Optional[str] = Header(None)):
    """Human approval required before any code is used for billing — the
    guardrail CareFlow's spec calls for explicitly."""
    _check_password(x_admin_password)
    return coding_agent.approve_suggestion(suggestion_id)
