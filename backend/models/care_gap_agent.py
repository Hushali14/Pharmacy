from __future__ import annotations
"""
A12 — Care Gap Agent (CareFlow MVP registry) — NEW

"Identifies overdue screenings, missed follow-ups, immunisation gaps, care
plan deviations. Alerts care team." (CareFlow spec)

Rule-based on purpose: a care-gap check is a data query, not a generative
task, so this stays deterministic and cheap to run often (e.g. nightly, or
every time the admin dashboard loads). Detected gaps are written to the
`care_gaps` table (deduplicated) and surfaced on the doctor's dashboard;
this agent never contacts the patient directly -- that is the Family
Navigator's (A06) / Appointment Reminder's (A08) job once a human decides
to act on the gap.
"""
from datetime import datetime, timedelta
from typing import Dict, List
from models.database import (get_all_patients, get_consent, get_clinical_history,
                              get_symptoms, get_appointment, get_exam_findings,
                              create_care_gap, get_open_care_gaps, resolve_care_gap)

FOLLOWUP_WINDOW_DAYS = 180  # a patient not seen again within 6 months of their last visit is "overdue"


def _days_since(date_str: str) -> int:
    try:
        d = datetime.fromisoformat(date_str.split(".")[0].replace("Z", ""))
    except Exception:
        return 0
    return (datetime.utcnow() - d).days


def scan_patient(patient_id: int) -> List[Dict]:
    """Checks one patient for gaps and records any new ones. Returns the
    gaps found on this scan (not the full open list)."""
    found = []

    consent = get_consent(patient_id)
    if not consent or not consent.get("data_consent"):
        gid = create_care_gap(patient_id, "missing_consent",
                               "Data consent not on file — required before further clinical use of records.",
                               "priority")
        found.append({"id": gid, "gap_type": "missing_consent"})

    history = get_clinical_history(patient_id)
    if not history or not history.get("chief_complaint"):
        gid = create_care_gap(patient_id, "incomplete_intake",
                               "Clinical history intake looks incomplete (no chief complaint recorded).",
                               "routine")
        found.append({"id": gid, "gap_type": "incomplete_intake"})

    symptoms = get_symptoms(patient_id)
    if symptoms and str(symptoms.get("photophobia", "")).lower() == "yes" and not get_exam_findings(patient_id):
        gid = create_care_gap(patient_id, "unreviewed_symptom",
                               "Photophobia flagged at intake but no exam findings recorded yet.",
                               "priority")
        found.append({"id": gid, "gap_type": "unreviewed_symptom"})

    appt = get_appointment(patient_id)
    findings = get_exam_findings(patient_id)
    if findings and appt:
        confirmed_at = appt.get("confirmed_at", "")
        if confirmed_at and _days_since(confirmed_at) > FOLLOWUP_WINDOW_DAYS:
            gid = create_care_gap(patient_id, "overdue_followup",
                                   f"No new visit recorded in over {FOLLOWUP_WINDOW_DAYS} days since last appointment.",
                                   "routine")
            found.append({"id": gid, "gap_type": "overdue_followup"})

    return found


def scan_all_patients() -> Dict:
    """Run across every patient -- the nightly/on-demand sweep."""
    all_patients = get_all_patients()
    total_found = 0
    per_patient = {}
    for p in all_patients:
        gaps = scan_patient(p["id"])
        if gaps:
            per_patient[p["id"]] = gaps
            total_found += len(gaps)
    return {"patients_scanned": len(all_patients), "new_gaps_found": total_found,
            "detail": per_patient}


def list_open_gaps(patient_id: int | None = None):
    return get_open_care_gaps(patient_id)


def mark_resolved(gap_id: int):
    resolve_care_gap(gap_id)
    return {"gap_id": gap_id, "status": "resolved"}
