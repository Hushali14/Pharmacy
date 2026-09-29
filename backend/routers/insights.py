from __future__ import annotations
from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import Optional
from config import ADMIN_PASSWORD
from models.result_insights import get_result_insights
from models.clinical_insights import get_clinical_insights
from models.database import get_clinical_insights_log

router = APIRouter(prefix="/insights", tags=["Clinical & Result Insights (A10, A15)"])


def _check_password(x_admin_password: Optional[str]):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(401, "Incorrect admin password.")


class InsightQuery(BaseModel):
    patient_id: int
    query: str = ""


# ── A15: Result Insights Agent ──────────────────────────────────────────────

@router.get("/results/{patient_id}")
async def result_insights(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    """Advisory-only: flags clinically significant exam values (e.g. IOP >21)
    and surfaces per-field trend history. Doctor/admin-only — this is
    provider-facing decision support, not shown to patients."""
    _check_password(x_admin_password)
    return get_result_insights(patient_id)


# ── A10: Clinical Insights Agent ────────────────────────────────────────────

@router.post("/clinical")
async def clinical_insights(data: InsightQuery, x_admin_password: Optional[str] = Header(None)):
    """Advisory-only: surfaces relevant guideline context / differential
    considerations for the doctor, based on recorded exam findings plus an
    optional free-text question. Every response is logged (see
    /insights/clinical/{patient_id}/log) for governance auditability."""
    _check_password(x_admin_password)
    return await get_clinical_insights(data.patient_id, data.query)


@router.get("/clinical/{patient_id}/log")
async def clinical_insights_log(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    _check_password(x_admin_password)
    return get_clinical_insights_log(patient_id)
