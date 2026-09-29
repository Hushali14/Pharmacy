from __future__ import annotations
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from models import accessibility_agent

router = APIRouter(prefix="/accessibility", tags=["Accessibility Agent (A07)"])


class AdaptRequest(BaseModel):
    text: str
    mode: str = "simplify"  # 'simplify' | 'screen_reader' | 'both'


class CarerProxyRequest(BaseModel):
    patient_id: int
    carer_name: str
    relation: str = ""


@router.post("/adapt")
async def adapt(data: AdaptRequest):
    """Open (no admin password) -- any patient/family-facing screen can
    call this to get an easier-to-follow version of any agent's text."""
    return accessibility_agent.adapt_response(data.text, data.mode)


@router.post("/carer-proxy")
async def mark_carer_proxy(data: CarerProxyRequest):
    return accessibility_agent.mark_carer_proxy_session(data.patient_id, data.carer_name, data.relation)
