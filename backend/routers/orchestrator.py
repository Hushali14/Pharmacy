from __future__ import annotations
from fastapi import APIRouter, HTTPException, Header
from pydantic import BaseModel
from typing import Optional, Dict, Any
from config import ADMIN_PASSWORD
from models.auth_security import require_admin_credential
from models.database import get_orchestrator_events, get_patient
from models.orchestrator import handle_event
from models.agent_monitor import health_dashboard
from models.context_manager import get_context, get_audit_trail
from models.operational_agents import (
    build_visit_companion, compliance_review, operations_analytics,
)

router = APIRouter(prefix="/orchestrator", tags=["Master Orchestrator (A39) / Health Monitor (A40) / Context Manager (A41)"])


def _check_password(x_admin_password: Optional[str]):
    require_admin_credential(x_admin_password, ADMIN_PASSWORD)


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


@router.get("/visit-companion/{patient_id}")
async def visit_companion(patient_id: int, language: str = "en",
                          x_admin_password: Optional[str] = Header(None)):
    """A18 creates a practical, non-clinical visit preparation checklist."""
    _check_password(x_admin_password)
    if not get_patient(patient_id):
        raise HTTPException(404, "Patient not found")
    try:
        return build_visit_companion(patient_id, language)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/compliance")
async def compliance_status(limit: int = 50,
                            x_admin_password: Optional[str] = Header(None)):
    """A33 lists clinical outputs awaiting clinician review and recorded agent events."""
    _check_password(x_admin_password)
    return compliance_review(limit)


@router.get("/analytics")
async def operations_status(x_admin_password: Optional[str] = Header(None)):
    """A34 returns aggregated, clinic-wide operational metrics."""
    _check_password(x_admin_password)
    return operations_analytics()
