from __future__ import annotations
from fastapi import APIRouter, HTTPException, Header
from typing import Optional
from config import ADMIN_PASSWORD
from models import care_gap_agent

router = APIRouter(prefix="/care-gaps", tags=["Care Gap Agent (A12)"])


def _check_password(x_admin_password: Optional[str]):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(401, "Incorrect admin password.")


@router.get("")
async def list_gaps(patient_id: Optional[int] = None, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return {"care_gaps": care_gap_agent.list_open_gaps(patient_id)}


@router.post("/scan")
async def scan_all(x_admin_password: Optional[str] = Header(None)):
    """Run the full-clinic sweep on demand (also worth putting on a nightly
    cron alongside the reminder/medication jobs)."""
    _check_password(x_admin_password)
    return care_gap_agent.scan_all_patients()


@router.post("/{patient_id}/scan")
async def scan_one(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return {"new_gaps": care_gap_agent.scan_patient(patient_id)}


@router.post("/{gap_id}/resolve")
async def resolve(gap_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return care_gap_agent.mark_resolved(gap_id)
