from __future__ import annotations
"""
A08 - Appointment Reminder Agent (CareFlow MVP registry)

CareFlow's spec calls for WhatsApp/SMS reminders at 48h/24h/2h before a
visit, plus a post-visit follow-up message. This clinic doesn't have a
Twilio account wired in yet, so the delivery channel today is email (the
same Gmail relay booking confirmations already use, sent to a patient's
linked-account email if they registered with one) -- the reminder
*schedule* and *record-keeping* (who was reminded, when, whether it sent)
is fully built and channel-agnostic. Adding Twilio WhatsApp/SMS later is
just a new branch in `_send()`; nothing else here changes.

Call `run_due_reminders()` on a schedule (Render Cron Job / GitHub Action /
an admin-panel "Send due reminders" button) -- it's idempotent, since
reminders already marked sent/cancelled/failed are never picked up again
(retry a failed one manually via the reminders API if needed).
"""
from datetime import datetime, timezone
from typing import Dict, List
from models.database import get_due_reminders, mark_reminder_sent, get_patient_contact
from models import notify


def _appointment_details(row: Dict) -> str:
    visit_type = row.get("visit_type") or "your visit"
    when = row.get("preferred_datetime") or "the scheduled time"
    return f"Visit type: {visit_type}\nWhen: {when}\nClinic: NeuroVista Eye Care"


def _send(reminder_row: Dict) -> bool:
    """Channel dispatch -- the rest of the engine doesn't care whether a
    reminder goes out by email, SMS, or WhatsApp."""
    contact = get_patient_contact(reminder_row["patient_id"])
    if not contact or contact.get("contact_type") != "email":
        # No linked email contact (patient registered without an account,
        # or registered with a phone-only account). This is exactly the
        # gap CareFlow's spec closes with Twilio SMS/WhatsApp -- swap in
        # that send here once a provider is connected.
        return False

    return notify.send_reminder_email(
        to_email=contact["contact"],
        patient_name=reminder_row["child_name"],
        kind=reminder_row["kind"],
        appointment_details=_appointment_details(reminder_row),
    )


def run_due_reminders() -> Dict:
    """Finds every reminder whose due_at has passed and attempts to send
    it. Returns a summary so a cron job / admin button can log or display
    what happened. Never raises -- one failed send must not block the rest
    of the batch."""
    now_iso = datetime.now(timezone.utc).isoformat()
    due = get_due_reminders(now_iso)
    sent, failed = 0, 0
    results: List[Dict] = []

    for r in due:
        try:
            ok = _send(r)
            mark_reminder_sent(r["id"], "sent" if ok else "failed")
            sent += int(ok); failed += int(not ok)
            results.append({"reminder_id": r["id"], "patient": r["child_name"],
                            "kind": r["kind"], "sent": ok})
        except Exception as e:
            mark_reminder_sent(r["id"], "failed")
            failed += 1
            results.append({"reminder_id": r["id"], "error": str(e)})

    return {"checked": len(due), "sent": sent, "failed": failed, "details": results}
