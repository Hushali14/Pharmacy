from __future__ import annotations
"""
A41 — Context Manager Agent (CareFlow MVP registry) — COMPLETING A PARTIAL AGENT

Before this file: A41 only covered family read-only share tokens
(models.database.create_family_share / get_family_view). CareFlow's actual
spec for A41 is much bigger: "Maintains the unified patient context graph.
Every agent reads shared context... and writes structured outputs back...
fully auditable and patient-accessible."

The heavy lifting (assembling the graph, audit logging) now lives in
models/database.py (get_unified_patient_context, log_context_access) so it
sits next to the tables it reads. This module is the clean front door every
other agent should import from, so "read the shared context" always looks
the same regardless of which agent is calling:

    from models.context_manager import get_context
    ctx = get_context(patient_id, "A11")   # A11 = Referral Drafting Agent
"""
from typing import Dict, Optional
from models.database import (get_unified_patient_context, log_context_access,
                              get_context_audit_log)


def get_context(patient_id: int, requesting_agent: str) -> Optional[Dict]:
    """Every agent should call this instead of querying tables directly --
    that's what makes it a *shared* context rather than N separate copies."""
    return get_unified_patient_context(patient_id, requesting_agent)


def log_write(patient_id: int, agent_id: str, field: str) -> None:
    """Call after any agent writes new clinical/administrative data, so the
    audit trail shows who changed what, not just who looked."""
    log_context_access(patient_id, agent_id, f"write:{field}")


def get_audit_trail(patient_id: int):
    """What DPDP Act / Privacy Act right-of-access requests read -- every
    agent that has touched this patient's record, and when."""
    return get_context_audit_log(patient_id)
