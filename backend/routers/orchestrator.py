from __future__ import annotations
from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import Optional, Dict, Any
from config import ADMIN_PASSWORD
from models.database import get_orchestrator_events, get_patient
from models.orchestrator import handle_event
from models.agent_monitor import health_dashboard
from models.context_manager import get_context, get_audit_trail

router = APIRouter(prefix="/orchestrator", tags=["Master Orchestrator (A39) / Health Monitor (A40) / Context Manager (A41)"])


def _check_password(x_admin_password: Optional[str]):
    if not ADMIN_PASSWORD:
        raise HTTPException(503, "Admin panel is disabled — set ADMIN_PASSWORD in backend/.env")
    if not x_admin_password or x_admin_password != ADMIN_PASSWORD:
        raise HTTPException(401, "Incorrect admin password.")


class EventTrigger(BaseModel):
    event_type: str
    patient_id: int
    payload: Optional[Dict[str, Any]] = None


@router.post("/event")
async def trigger_event(data: EventTrigger, x_admin_password: Optional[str] = Header(None)):
    """Manually re-run an orchestration chain (e.g. from the admin panel's
    'Re-check this patient' button). Most events fire automatically from
    the relevant save endpoint — this is for on-demand re-runs."""
    _check_password(x_admin_password)
    if not get_patient(data.patient_id):
        raise HTTPException(404, "Patient not found")
    return await handle_event(data.event_type, data.patient_id, data.payload)


@router.get("/events")
async def recent_events(patient_id: Optional[int] = None, limit: int = 50,
                        x_admin_password: Optional[str] = Header(None)):
    """A39's activity feed -- what the CareFlow dashboard tab shows: every
    routing decision the orchestrator has made, most recent first."""
    _check_password(x_admin_password)
    return {"events": get_orchestrator_events(patient_id, limit)}


@router.get("/health")
async def agent_health(x_admin_password: Optional[str] = Header(None)):
    """A40's dashboard -- per-agent call counts, error rates, latency."""
    _check_password(x_admin_password)
    return health_dashboard()


@router.get("/context/{patient_id}")
async def unified_context(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    """A41's shared context graph for one patient -- everything every
    agent knows, in one place."""
    _check_password(x_admin_password)
    ctx = get_context(patient_id, "dashboard_view")
    if not ctx:
        raise HTTPException(404, "Patient not found")
    return ctx


@router.get("/context/{patient_id}/audit")
async def context_audit(patient_id: int, x_admin_password: Optional[str] = Header(None)):
    """DPDP Act / Privacy Act right-of-access: every agent that has read or
    written this patient's shared context, and when."""
    _check_password(x_admin_password)
    return {"audit_log": get_audit_trail(patient_id)}
