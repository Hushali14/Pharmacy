from __future__ import annotations
"""
A13 — Clinical Assistant Agent (CareFlow MVP registry)

CareFlow scopes this as: "personal AI assistant for each doctor — manages
task/follow-up reminders, note templates, and handles prescription template
generation ... for complex ophthalmic presentations." Task/follow-up
reminders are plain CRUD (see database.doctor_tasks helpers, exposed via
routers/assistant.py). This module is the other half: matching a captured
diagnosis to a standard ophthalmology prescription/management template so
the doctor starts from a draft instead of a blank note.

Deliberately template-lookup, not LLM-generated: CareFlow's guardrails
require prescriptions to always pass a doctor review gate before being
finalised, and a fixed, clinically-reviewable template set is easier to
audit/govern than free-generated prescription text. A doctor edits/approves
before anything is saved — this only ever returns a starting draft.
"""
from typing import Dict, List, Optional

# Diagnosis keyword -> starter template. Keys are matched case-insensitively
# as substrings of the diagnosis text captured by the Clinical Scribe.
PRESCRIPTION_TEMPLATES: Dict[str, Dict] = {
    "amblyopia": {
        "management": "Patching therapy (dominant eye) — start 2 hrs/day, review in 6 weeks. "
                       "Consider atropine penalization if patching non-compliant.",
        "follow_up_weeks": 6,
        "advice": "Encourage near-vision activities during patching hours (reading, drawing).",
    },
    "convergence insufficiency": {
        "management": "Home-based convergence (pencil push-up / Brock string) exercises, "
                       "3x daily, 10-15 min sessions.",
        "follow_up_weeks": 4,
        "advice": "Reassess NPC and symptom diary at follow-up.",
    },
    "esotropia": {
        "management": "Cycloplegic refraction with full hypermetropic correction if accommodative "
                       "component suspected; reassess alignment with glasses in situ.",
        "follow_up_weeks": 6,
        "advice": "If non-accommodative or residual deviation persists, discuss surgical options.",
    },
    "exotropia": {
        "management": "Monitor control (intermittent vs constant); orthoptic exercises for "
                       "fusional convergence if intermittent and well-controlled.",
        "follow_up_weeks": 8,
        "advice": "Surgical referral if constant or control deteriorating.",
    },
    "glaucoma": {
        "management": "Repeat IOP + gonioscopy; consider IOP-lowering topical therapy per "
                       "standard first-line protocol pending confirmed diagnosis.",
        "follow_up_weeks": 2,
        "advice": "Flag for glaucoma screening pathway — visual field + OCT RNFL if available.",
    },
    "nystagmus": {
        "management": "Document null point / head posture; baseline visual acuity in primary "
                       "and preferred head position.",
        "follow_up_weeks": 12,
        "advice": "Consider neuro-ophthalmology / paediatric neurology referral if acquired or "
                   "accompanied by other neurological signs.",
    },
    "papilledema": {
        "management": "Urgent — do not manage in routine follow-up.",
        "follow_up_weeks": 0,
        "advice": "Immediate neuroimaging referral; treat as raised-ICP red flag.",
    },
}


def suggest_prescription_template(diagnosis_text: str) -> Optional[Dict]:
    """Returns the best-matching starter template for a free-text diagnosis
    string, or None if nothing matches (doctor writes from scratch)."""
    if not diagnosis_text:
        return None
    text = diagnosis_text.lower()
    for key, template in PRESCRIPTION_TEMPLATES.items():
        if key in text:
            return {"matched_on": key, **template}
    return None


def list_known_templates() -> List[str]:
    return sorted(PRESCRIPTION_TEMPLATES.keys())
