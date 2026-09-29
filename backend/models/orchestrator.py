from __future__ import annotations
"""
A39 — Master Orchestrator (CareFlow MVP registry) — NEW, closes the biggest gap

Before this file, every module in NeuroVista ran on its own fixed script —
symptoms were saved, exam findings were saved, reminders ran on their own
schedule, but nothing actually connected them. CareFlow's spec: "Routes
every user request to the appropriate agent(s), manages multi-agent
workflows, resolves conflicts between agent outputs, maintains task state."

This MVP version is an EVENT ROUTER, not a full NLU intent classifier
(CareFlow's target architecture uses a fine-tuned Mistral 7B for that,
which needs a GPU host this MVP doesn't have) — every place in the app that
already knows "something just happened" (a symptom was submitted, an exam
was completed, a patient registered) calls `handle_event(...)` here instead
of doing nothing further, and this decides which agent(s) should react and
in what order. Every routing decision is logged to orchestrator_events, so
"why did the system do X" is always answerable.

This is real, working glue: it is what makes NeuroVista's separate modules
behave like ONE system instead of six unconnected tools.
"""
from typing import Dict, Any
from models.database import log_orchestrator_event
from models.symptom_triage import triage_patient
from models.care_gap_agent import scan_patient as scan_care_gaps
from models import result_insights
from models import notify


async def _raise_handoff(tier: str, source_agent: str, reason: str, patient_id: int, context: str = ""):
    """Local helper mirroring routers/handoff.py's raise_escalation so the
    orchestrator can trigger A42 without an HTTP round-trip to itself."""
    from models.database import create_escalation, get_patient
    patient = get_patient(patient_id) or {}
    eid = create_escalation(tier, source_agent, reason, patient_id, context)
    notify.send_escalation_alert(reason, tier, patient.get("child_name", ""))
    return eid


async def handle_event(event_type: str, patient_id: int, payload: Dict[str, Any] | None = None) -> Dict:
    """The single entry point every part of the app calls when something
    happens. Returns a summary of which agents ran and what they decided,
    so the caller (a router, usually) can also show the result to a human
    if needed."""
    payload = payload or {}
    agents_run = []
    summary_parts = []

    if event_type == "symptom_submitted":
        agents_run.append("A03")
        triage = triage_patient(patient_id, payload.get("free_text", ""))
        summary_parts.append(f"A03 triage tier={triage['tier']}")
        if triage["tier"] in ("urgent", "emergency"):
            agents_run.append("A42")
            await _raise_handoff(triage["tier"], "A03_symptom_triage",
                                  "; ".join(triage["reasons"]), patient_id)
            summary_parts.append(f"A42 escalation raised ({triage['tier']})")
        result = {"triage": triage}

    elif event_type == "exam_completed":
        agents_run.append("A15")
        alert = result_insights.check_and_notify_abnormal_results(patient_id)
        summary_parts.append(f"A15 flagged={alert['flagged']}")

        agents_run.append("A12")
        gaps = scan_care_gaps(patient_id)
        if gaps:
            summary_parts.append(f"A12 found {len(gaps)} new care gap(s)")

        result = {"result_insights": alert, "care_gaps_found": gaps}

    elif event_type == "patient_registered":
        agents_run.append("A12")
        gaps = scan_care_gaps(patient_id)
        summary_parts.append(f"A12 initial scan: {len(gaps)} gap(s)")
        result = {"care_gaps_found": gaps}

    elif event_type == "missed_doses_detected":
        agents_run.append("A42")
        eid = await _raise_handoff("soft", "A04_medication_agent",
                                    f"3+ unconfirmed medication doses for patient {patient_id}",
                                    patient_id, str(payload))
        summary_parts.append("A42 soft flag raised for missed doses")
        result = {"escalation_id": eid}

    else:
        result = {"note": f"No orchestration rule defined for event '{event_type}' yet."}
        summary_parts.append("no-op (unrecognized event)")

    summary = "; ".join(summary_parts)
    log_orchestrator_event(event_type, agents_run, summary, patient_id)
    return {"event_type": event_type, "patient_id": patient_id, "agents_run": agents_run,
            "summary": summary, "result": result}
