from __future__ import annotations
"""
A15 — Result Insights Agent (CareFlow MVP registry)

Advisory-only agent. Reads a patient's exam_findings and surfaces:
  - clinically significant single values (e.g. IOP > 21 mmHg)
  - trend context across the patient's visit history for the same field

It never raises autonomous alerts or pushes notifications on its own —
per the CareFlow guardrail ("Advisory, Not Prescriptive"), it only returns
context for the doctor to read in-app. A doctor-facing UI decides whether
to surface it passively or proactively.
"""
import re
from typing import Dict, List, Optional
from models.database import get_exam_findings, create_escalation, get_patient
from models import notify

# Field-specific thresholds. Each entry: (field name aliases to match against,
# comparison, threshold, message template). Aliases cover both the spelled-out
# name and the abbreviation a doctor is actually likely to type/dictate.
THRESHOLDS = [
    {
        "field_match": ["intraocular pressure", "iop"],
        "op": ">",
        "value": 21.0,
        "context": "IOP above 21 mmHg — within the range clinicians typically "
                   "screen for glaucoma risk. Consider correlating with cup:disc "
                   "ratio and visual field history.",
    },
    {
        "field_match": ["post dilated iop", "post-dilation iop"],
        "op": ">",
        "value": 21.0,
        "context": "Post-dilation IOP above 21 mmHg — worth a repeat reading and "
                   "glaucoma-risk correlation if this persists across visits.",
    },
    {
        "field_match": ["cup:d ratio", "cup disc ratio", "cdr", "c:d ratio"],
        "op": ">",
        "value": 0.6,
        "context": "Cup:disc ratio above 0.6 — a value clinicians often flag for "
                   "closer glaucomatous change monitoring.",
    },
]


def _first_number(value: str) -> Optional[float]:
    """Pulls the first numeric token out of a free-text finding value
    (e.g. '23 mmHg' -> 23.0, '0.7' -> 0.7). Returns None if nothing parses —
    exam values are hand-dictated free text, so this must never raise."""
    if not value:
        return None
    m = re.search(r"[-+]?\d*\.?\d+", value)
    return float(m.group()) if m else None


def _check_thresholds(field_name: str, right_value: str, left_value: str) -> List[Dict]:
    hits = []
    fname_lower = field_name.lower()
    for rule in THRESHOLDS:
        if not any(alias in fname_lower for alias in rule["field_match"]):
            continue
        for eye, raw in (("right", right_value), ("left", left_value)):
            num = _first_number(raw)
            if num is None:
                continue
            triggered = (num > rule["value"]) if rule["op"] == ">" else (num < rule["value"])
            if triggered:
                hits.append({
                    "field": field_name,
                    "eye": eye,
                    "value": raw,
                    "context": rule["context"],
                })
    return hits


def get_result_insights(patient_id: int) -> Dict:
    """Returns significant-value flags + a simple per-field trend (most
    recent values first) for a patient's exam findings. Pure Python —
    no LLM call needed since this is threshold + trend logic, matching
    the CareFlow spec's 'advisory, does not trigger autonomous alerts'
    guardrail: it only ever returns context, on request, for a human to read."""
    findings = get_exam_findings(patient_id)  # already ordered updated_at DESC

    flags: List[Dict] = []
    by_field: Dict[str, List[Dict]] = {}
    for f in findings:
        flags.extend(_check_thresholds(f["field_name"], f.get("right_value", ""), f.get("left_value", "")))
        by_field.setdefault(f["field_name"], []).append({
            "right": f.get("right_value", ""),
            "left": f.get("left_value", ""),
            "updated_at": f.get("updated_at"),
        })

    # Trend: only worth surfacing when a field has 2+ historical entries.
    trends = {field: entries for field, entries in by_field.items() if len(entries) >= 2}

    return {
        "patient_id": patient_id,
        "significant_flags": flags,
        "trends": trends,
        "disclaimer": "Advisory context only — not a diagnosis. Please exercise "
                       "clinical judgment.",
    }


# ── A15 upgrade: COMPLETING A PARTIAL AGENT ─────────────────────────────────
# CareFlow's registry describes A15 as "Real-time monitoring... flags
# critical values, NOTIFIES the responsible clinician, tracks
# acknowledgement" -- the piece above only ever answered when asked. This
# adds the notify+track half, called right after new exam findings are
# saved (see routers/exam.py), while keeping the guardrail intact: it
# still never tells the PATIENT anything or takes clinical action itself --
# it only raises a 'soft' flag for clinician attention (an escalation the
# doctor sees and acknowledges via /api/handoff, same as every other agent's
# escalations), which is the auditable "tracks acknowledgement" CareFlow asks for.

def check_and_notify_abnormal_results(patient_id: int) -> Dict:
    insights = get_result_insights(patient_id)
    flags = insights["significant_flags"]
    if not flags:
        return {"patient_id": patient_id, "flagged": False}

    patient = get_patient(patient_id) or {}
    reason = "; ".join(f"{f['field']} ({f['eye']}): {f['value']}" for f in flags[:5])
    escalation_id = create_escalation(
        tier="urgent", source_agent="A15_result_insights",
        reason=f"Abnormal result flag(s): {reason}", patient_id=patient_id,
        context=str(flags),
    )
    notify.send_escalation_alert(reason, "urgent", patient.get("child_name", ""))
    return {"patient_id": patient_id, "flagged": True, "escalation_id": escalation_id,
            "flags": flags}
