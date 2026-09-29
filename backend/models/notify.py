from __future__ import annotations
import smtplib
from email.mime.text import MIMEText
from config import GMAIL_USER, GMAIL_APP_PASSWORD


def send_booking_confirmation_email(to_email: str, patient_name: str, appointment_details: str) -> bool:
    """Sends a booking-confirmation email via Gmail's free SMTP relay.
    Requires GMAIL_USER + GMAIL_APP_PASSWORD (a 16-char Google 'app password',
    not the account password) in backend/.env. Returns True/False instead of
    raising, so a notification failure never breaks the booking flow itself."""
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        print("⚠️  GMAIL_USER/GMAIL_APP_PASSWORD not set — skipping confirmation email")
        return False

    body = (
        f"Hi,\n\n"
        f"Your appointment at NeuroVista Eye Care has been confirmed.\n\n"
        f"Patient: {patient_name}\n"
        f"{appointment_details}\n\n"
        f"— NeuroVista Eye Care\n"
    )
    msg = MIMEText(body)
    msg["Subject"] = "Appointment Confirmed — NeuroVista Eye Care"
    msg["From"] = GMAIL_USER
    msg["To"] = to_email

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=10) as server:
            server.starttls()
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_USER, [to_email], msg.as_string())
        return True
    except Exception as e:
        print(f"❌ Booking confirmation email failed: {e}")
        return False


# ── A08: Appointment Reminder Agent ─────────────────────────────────────────

REMINDER_SUBJECTS = {
    "48h": "Reminder: your NeuroVista Eye Care visit is in 2 days",
    "24h": "Reminder: your NeuroVista Eye Care visit is tomorrow",
    "2h":  "Reminder: your NeuroVista Eye Care visit is in 2 hours",
    "followup": "Thanks for visiting NeuroVista Eye Care",
}


def send_reminder_email(to_email: str, patient_name: str, kind: str,
                        appointment_details: str) -> bool:
    """Sends one reminder/follow-up email for a given slot kind
    ('48h'/'24h'/'2h'/'followup'). Same Gmail SMTP relay as booking
    confirmations — swap this for a Twilio WhatsApp/SMS send() once that
    channel is wired in, without changing the calling code in reminder_engine.py."""
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        print("⚠️  GMAIL_USER/GMAIL_APP_PASSWORD not set — skipping reminder email")
        return False
    if not to_email:
        return False

    if kind == "followup":
        body = (
            f"Hi,\n\nThank you for visiting NeuroVista Eye Care today.\n\n"
            f"{appointment_details}\n\n"
            f"If you have any questions about your visit or next steps, please reach out.\n\n"
            f"— NeuroVista Eye Care"
        )
    else:
        body = (
            f"Hi,\n\nThis is a reminder about your upcoming visit at NeuroVista Eye Care.\n\n"
            f"Patient: {patient_name}\n{appointment_details}\n\n"
            f"Please avoid contact lenses before the visit if a dilated exam is expected.\n"
            f"Reply to this email if you need to reschedule.\n\n"
            f"— NeuroVista Eye Care"
        )

    msg = MIMEText(body)
    msg["Subject"] = REMINDER_SUBJECTS.get(kind, "NeuroVista Eye Care — Appointment Reminder")
    msg["From"] = GMAIL_USER
    msg["To"] = to_email

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=10) as server:
            server.starttls()
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_USER, [to_email], msg.as_string())
        return True
    except Exception as e:
        print(f"❌ Reminder email ({kind}) failed: {e}")
        return False


# ── A04: Medication Reminder Agent ──────────────────────────────────────────

def send_medication_reminder_email(to_email: str, patient_name: str, due_at: str,
                                    reminder_id: int) -> bool:
    """Same Gmail relay pattern as A08's send_reminder_email -- swap for
    Twilio SMS/WhatsApp later without touching medication_agent.py."""
    if not GMAIL_USER or not GMAIL_APP_PASSWORD or not to_email:
        print("⚠️  GMAIL_USER/GMAIL_APP_PASSWORD not set — skipping medication reminder email")
        return False

    body = (
        f"Hi,\n\nThis is a reminder for {patient_name}'s scheduled medication dose "
        f"(around {due_at}).\n\n"
        f"Please give the dose as prescribed by Dr. Trupti Kadam Lambat, and let the "
        f"clinic know if you notice any side effects.\n\n"
        f"— NeuroVista Eye Care"
    )
    msg = MIMEText(body)
    msg["Subject"] = "Medication Reminder — NeuroVista Eye Care"
    msg["From"] = GMAIL_USER
    msg["To"] = to_email

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=10) as server:
            server.starttls()
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_USER, [to_email], msg.as_string())
        return True
    except Exception as e:
        print(f"❌ Medication reminder email failed: {e}")
        return False


# ── A06: Family Navigator Agent ─────────────────────────────────────────────

def send_family_update_email(to_email: str, patient_name: str, summary: str) -> bool:
    if not GMAIL_USER or not GMAIL_APP_PASSWORD or not to_email:
        print("⚠️  GMAIL_USER/GMAIL_APP_PASSWORD not set — skipping family update email")
        return False
    body = f"Hi,\n\nHere's an update on {patient_name}'s care:\n\n{summary}\n\n— NeuroVista Eye Care"
    msg = MIMEText(body)
    msg["Subject"] = f"Care Update — {patient_name} — NeuroVista Eye Care"
    msg["From"] = GMAIL_USER
    msg["To"] = to_email
    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=10) as server:
            server.starttls()
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_USER, [to_email], msg.as_string())
        return True
    except Exception as e:
        print(f"❌ Family update email failed: {e}")
        return False


# ── A42: Human Handoff Coordinator ──────────────────────────────────────────

def send_escalation_alert(reason: str, tier: str, patient_name: str = "") -> bool:
    """Notifies the doctor/admin inbox for 'urgent' and 'emergency' tier
    escalations (a 'soft' flag just queues in the admin panel and does not
    interrupt anyone). Reuses the same Gmail relay as patient-facing mail,
    sent to the clinic's own GMAIL_USER inbox rather than a patient."""
    if tier == "soft":
        return True  # soft flags are queue-only, no interrupt notification
    if not GMAIL_USER or not GMAIL_APP_PASSWORD:
        print(f"⚠️  Escalation ({tier}) raised but GMAIL not configured to alert staff: {reason}")
        return False

    body = (
        f"A {tier.upper()} escalation was raised by NeuroVista AI.\n\n"
        f"Patient: {patient_name or '(not specified)'}\n"
        f"Reason: {reason}\n\n"
        f"Please check the admin panel for full context."
    )
    msg = MIMEText(body)
    msg["Subject"] = f"[NeuroVista AI] {tier.upper()} escalation" + (f" — {patient_name}" if patient_name else "")
    msg["From"] = GMAIL_USER
    msg["To"] = GMAIL_USER

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=10) as server:
            server.starttls()
            server.login(GMAIL_USER, GMAIL_APP_PASSWORD)
            server.sendmail(GMAIL_USER, [GMAIL_USER], msg.as_string())
        return True
    except Exception as e:
        print(f"❌ Escalation alert email failed: {e}")
        return False
