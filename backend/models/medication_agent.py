from __future__ import annotations
"""
A04 — Medication Reminder Agent (CareFlow MVP registry) — NEW

"Smart dose reminders, refill alerts, missed dose follow-up, side effect
check-ins, caregiver notifications." (CareFlow spec)

Follows the exact same channel pattern as the already-built A08 Appointment
Reminder Agent (models/reminder_engine.py): reminders are scheduled as rows
up front, and a scheduled job (`run_due_medication_reminders`, same as
`run_due_reminders`) sends whatever is due right now via the clinic's Gmail
relay -- SMS/WhatsApp is a drop-in swap of `_send()` once Twilio is added,
nothing else here changes.
"""
from datetime import datetime, timedelta
from typing import Dict, List
from models.database import (add_medication, get_medications, deactivate_medication,
                              queue_medication_reminder, get_due_medication_reminders,
                              mark_medication_reminder_sent, confirm_medication_dose,
                              get_missed_medication_reminders, get_patient, get_patient_contact)
from models import notify


def prescribe_medication(patient_id: int, drug_name: str, dosage: str, frequency: str,
                          times_per_day: int, start_date: str, end_date: str | None,
                          instructions: str = "") -> Dict:
    """Doctor (or Clinical Assistant Agent A13 on the doctor's behalf) logs a
    medication; this immediately schedules the first week of reminder slots."""
    med_id = add_medication(patient_id, drug_name, dosage, frequency, times_per_day,
                             start_date, end_date, instructions)
    _schedule_reminders(med_id, patient_id, start_date, times_per_day, days_ahead=7)
    return {"medication_id": med_id, "status": "active", "reminders_scheduled": True}


def _schedule_reminders(medication_id: int, patient_id: int, start_date: str,
                         times_per_day: int, days_ahead: int = 7) -> None:
    try:
        start = datetime.fromisoformat(start_date)
    except Exception:
        start = datetime.utcnow()
    slot_hours = [9, 14, 20][:max(1, min(times_per_day, 3))]  # simple morning/afternoon/night slots
    for day in range(days_ahead):
        day_date = start + timedelta(days=day)
        for h in slot_hours:
            due_at = day_date.replace(hour=h, minute=0, second=0, microsecond=0)
            if due_at >= datetime.utcnow():
                queue_medication_reminder(medication_id, patient_id, due_at.isoformat())


def stop_medication(medication_id: int) -> Dict:
    deactivate_medication(medication_id)
    return {"medication_id": medication_id, "status": "stopped"}


def list_medications(patient_id: int, active_only: bool = True) -> List[Dict]:
    return get_medications(patient_id, active_only)


def run_due_medication_reminders() -> Dict:
    """Call on a schedule (Render Cron / GitHub Action) -- idempotent, only
    ever sends a given reminder row once."""
    now_iso = datetime.utcnow().isoformat()
    due = get_due_medication_reminders(now_iso)
    sent, failed = 0, 0
    for r in due:
        ok = False
        patient = get_patient(r["patient_id"])
        contact = get_patient_contact(r["patient_id"])
        if patient and contact and contact.get("contact_type") == "email":
            ok = notify.send_medication_reminder_email(
                to_email=contact["contact"],
                patient_name=patient.get("child_name", "Patient"),
                due_at=r["due_at"],
                reminder_id=r["id"],
            )
        mark_medication_reminder_sent(r["id"])
        sent += int(ok); failed += int(not ok)
    return {"checked": len(due), "sent": sent, "failed": failed}


def confirm_dose_taken(reminder_id: int) -> Dict:
    """Caregiver taps 'dose given' in the app -- closes the loop so a missed
    dose can be told apart from a confirmed one."""
    confirm_medication_dose(reminder_id)
    return {"reminder_id": reminder_id, "status": "confirmed"}


def check_missed_doses(patient_id: int) -> Dict:
    """Missed-dose follow-up: any reminder that was sent but never
    confirmed. The Master Orchestrator (A39) can escalate a run of missed
    doses to the Family Navigator (A06) or a soft handoff (A42)."""
    missed = get_missed_medication_reminders(patient_id)
    return {
        "patient_id": patient_id,
        "missed_count": len(missed),
        "missed": missed,
        "escalate": len(missed) >= 3,  # 3+ unconfirmed doses in a row -> worth a human nudge
    }
