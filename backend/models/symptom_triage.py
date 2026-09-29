from __future__ import annotations
"""
A03 — Symptom Checker & Triage Agent (CareFlow MVP registry) — COMPLETING A PARTIAL AGENT

Before this file: the Symptom Checker module only *collected* symptoms into
a form (see database.save_symptom_field) with no urgency scoring or routing,
so a genuinely urgent case and a routine one looked identical to the doctor
until the visit. CareFlow's spec for A03 is "pre-consultation symptom
assessment, urgency scoring (non-diagnostic), routes to right care type."

This module is deliberately RULE-BASED, not LLM-based: urgency/safety
scoring is a guardrail-critical function, and a fixed, clinically-reviewable
red-flag list is safer and more auditable here than a generative model
guessing. It NEVER diagnoses — it only decides how fast a human needs to
look at the case, which is exactly what CareFlow calls "non-diagnostic
triage." Dr. Trupti (or any clinician) can edit RED_FLAGS below any time —
that IS the "quarterly guardrail review" CareFlow's compliance section asks for.
"""
from typing import Dict, List
from models.database import get_symptoms, save_symptom_field

# Red-flag terms -> (urgency tier, human-readable reason). Tiers match the
# Human Handoff Coordinator's (A42) three tiers exactly, so this agent can
# hand off directly.
RED_FLAGS = {
    "sudden vision loss":        ("emergency", "Possible sudden vision loss reported"),
    "sudden loss of vision":     ("emergency", "Possible sudden vision loss reported"),
    "eye trauma":                ("emergency", "Eye trauma / injury reported"),
    "chemical in eye":           ("emergency", "Chemical exposure to the eye reported"),
    "severe eye pain":           ("urgent", "Severe eye pain reported"),
    "sudden double vision":      ("urgent", "Sudden-onset double vision reported"),
    "new squint":                ("urgent", "New-onset squint / eye turn reported"),
    "white reflex":              ("urgent", "White pupillary reflex reported — needs prompt review"),
    "severe headache":           ("urgent", "Severe headache alongside eye symptoms"),
    "seizure":                   ("urgent", "Seizure activity reported"),
    "swelling around eye":       ("urgent", "Peri-orbital swelling reported"),
}

ROUTINE_SYMPTOMS = [
    "eye_turn", "eye_rubbing", "photophobia", "ptosis", "head_tilt",
]


def score_urgency(free_text: str = "", structured: Dict | None = None) -> Dict:
    """Non-diagnostic urgency score from free-text complaint + structured
    symptom flags already on file. Returns a tier CareFlow's A42 Handoff
    Coordinator understands directly ('soft' | 'urgent' | 'emergency')."""
    text = (free_text or "").lower()
    hits: List[str] = []
    tier = "soft"

    for phrase, (flag_tier, reason) in RED_FLAGS.items():
        if phrase in text:
            hits.append(reason)
            if flag_tier == "emergency":
                tier = "emergency"
            elif flag_tier == "urgent" and tier != "emergency":
                tier = "urgent"

    structured = structured or {}
    # A cluster of several structured red flags together bumps a routine
    # case up to 'urgent' even with no alarming free text.
    flagged_structured = [k for k in ("headache", "photophobia", "double_vision", "nystagmus")
                          if str(structured.get(k, "")).lower() in ("yes", "true", "1")]
    if len(flagged_structured) >= 2 and tier == "soft":
        tier = "urgent"
        hits.append(f"Multiple concerning symptoms together: {', '.join(flagged_structured)}")

    return {
        "tier": tier,               # 'soft' | 'urgent' | 'emergency'
        "reasons": hits or ["No red-flag symptoms detected — routine triage"],
        "non_diagnostic": True,
        "disclaimer": "This is a routing score, not a diagnosis. Final assessment is always the doctor's.",
    }


def triage_patient(patient_id: int, free_text: str = "") -> Dict:
    """Full A03 flow: reads recorded structured symptoms for this patient,
    scores urgency, and returns a result ready for the Master Orchestrator
    (A39) to act on -- e.g. calling the Human Handoff Coordinator (A42) if
    tier is 'urgent'/'emergency'."""
    structured = get_symptoms(patient_id) or {}
    result = score_urgency(free_text, structured)
    result["patient_id"] = patient_id
    return result
