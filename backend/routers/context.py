from __future__ import annotations
from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import Optional
from config import ADMIN_PASSWORD
from models.database import (get_unified_patient_context, create_family_share,
                              get_family_share, revoke_family_share,
                              list_family_shares, get_family_view)

router = APIRouter(prefix="/context", tags=["Context Manager Agent (A41) / Family Sharing"])


def _check_password(x_admin_password: Optional[str]):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(401, "Incorrect admin password.")


@router.get("/{patient_id}")
async def unified_context(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    """A41's core function — one aggregated read across registration,
    consent, history, symptoms, appointment, and exam findings, for any
    agent/UI that needs the full patient picture instead of five separate
    calls. Doctor/admin-only (full clinical detail included)."""
    _check_password(x_admin_password)
    ctx = get_unified_patient_context(patient_id)
    if not ctx:
        raise HTTPException(404, "Patient not found")
    return ctx


# ── Family Record Sharing (Module 10) ───────────────────────────────────────

class ShareCreate(BaseModel):
    patient_id: int
    label: str = ""


@router.post("/family-share")
async def create_share(data: ShareCreate, x_admin_password: Optional[str] = Header(None)):
    """Doctor/admin issues a read-only link for a family member. Per
    CareFlow's India-MVP scope, no consent workflow is required — the
    token itself is the access control, and it's revocable at any time."""
    _check_password(x_admin_password)
    token = create_family_share(data.patient_id, data.label)
    return {"token": token, "share_url": f"/family?token={token}"}


@router.get("/family-share/{patient_id}/list")
async def list_shares(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return list_family_shares(patient_id)


@router.post("/family-share/{token}/revoke")
async def revoke_share(token: str, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    revoke_family_share(token)
    return {"status": "revoked"}


@router.get("/family-view/{token}")
async def family_view(token: str):
    """Public (no admin password) — this IS the access control surface for
    family members. Deliberately restricted: upcoming appointment + a
    diagnosis summary only. No consultation notes, no full exam findings,
    no clinical history — per CareFlow's family-sharing scope boundary."""
    share = get_family_share(token)
    if not share:
        raise HTTPException(404, "This link is invalid or has been revoked.")
    return get_family_view(share["patient_id"])


# ── A06: Family Navigator Agent — COMPLETING A PARTIAL AGENT ───────────────
# Everything above this line only let a family member VIEW a restricted
# record. These two endpoints add the active "navigator" half of A06:
# a proactive plain-language update, and a Q&A channel, both reachable via
# the same share token (no separate login for family members).

class FamilyQuestion(BaseModel):
    question: str


@router.post("/family-view/{token}/ask")
async def family_ask(token: str, data: FamilyQuestion):
    share = get_family_share(token)
    if not share:
        raise HTTPException(404, "This link is invalid or has been revoked.")
    from models.family_navigator_agent import ask_family_question
    return await ask_family_question(share["patient_id"], data.question)


@router.post("/family-share/{patient_id}/send-update")
async def send_family_update(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    """Doctor/admin triggers a proactive family update after a visit (also
    called automatically by the orchestrator on 'exam_completed' in a
    future pass — wired here first as an explicit action so it can be
    reviewed before being made fully automatic)."""
    _check_password(x_admin_password)
    from models.family_navigator_agent import generate_visit_summary
    return await generate_visit_summary(patient_id)
