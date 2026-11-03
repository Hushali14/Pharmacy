from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from models.agent_monitor import monitored
from models.database import get_appointment, get_conn, get_patient, get_video_sessions


@monitored("A18")
def build_visit_companion(patient_id: int, language: str = "en") -> Dict[str, Any]:
    patient = get_patient(patient_id)
    if not patient:
        raise ValueError("Patient not found.")

    appointment = get_appointment(patient_id)
    sessions = [
        session for session in get_video_sessions(patient_id)
        if session.get("status") == "scheduled"
        and _is_upcoming(session.get("scheduled_at", ""))
    ]
    upcoming_session = sessions[0] if sessions else None

    language_key = (language or patient.get("language") or "en").lower()
    translated = {
        "hi": [
            "पिछली आंखों की रिपोर्ट और चश्मा साथ लाएं।",
            "चल रही दवाओं या आई-ड्रॉप्स के नाम/डिब्बे साथ रखें; डॉक्टर की सलाह के बिना दवा न बदलें।",
            "यदि मरीज बच्चा है, तो माता-पिता या अभिभावक साथ रहें।",
            "आने से पहले क्लिनिक से समय और स्थान की पुष्टि करें।",
        ],
        "hinglish": [
            "Pichhli eye reports aur chashma saath laayein.",
            "Current medicines ya eye drops ke naam/pack saath rakhein; doctor ki salah ke bina dose change na karein.",
            "Patient bachcha hai to parent ya guardian saath aayein.",
            "Aane se pehle clinic se appointment time aur location confirm karein.",
        ],
    }
    checklist = translated.get(language_key, [
        "Bring previous eye reports and glasses.",
        "Bring the names or packs of current medicines or eye drops; do not change doses without the clinician's advice.",
        "If the patient is a child, have a parent or guardian attend.",
        "Confirm the appointment time and clinic location before travelling.",
    ])
    if upcoming_session:
        checklist.append("For a video visit, check your camera and internet connection before joining.")

    if upcoming_session:
        appointment_summary: Optional[Dict[str, Any]] = {
            "type": "video",
            "scheduled_at": upcoming_session.get("scheduled_at"),
            "duration_min": upcoming_session.get("duration_min"),
            "status": upcoming_session.get("status"),
        }
    elif appointment:
        appointment_summary = {
            "type": appointment.get("visit_type") or "in-person",
            "requested_datetime": appointment.get("preferred_datetime"),
            "special_needs": appointment.get("special_needs") or "",
            "status": "request_on_file",
        }
    else:
        appointment_summary = None

    return {
        "agent_id": "A18",
        "patient_id": patient_id,
        "patient_name": patient.get("child_name", ""),
        "appointment": appointment_summary,
        "appointment_note": (
            "No appointment details are on file. Confirm the visit directly with the clinic."
            if not appointment_summary else
            "Appointment details are shown as recorded; confirm any changes with the clinic."
        ),
        "checklist": checklist,
        "clinical_advice": False,
    }


@monitored("A33")
def compliance_review(limit: int = 50) -> Dict[str, Any]:
    limit = max(1, min(int(limit), 200))
    conn = get_conn()
    try:
        c = conn.cursor()
        pending_total = (
            _count(c, "SELECT COUNT(*) AS total FROM soap_notes WHERE approved=0")
            + _count(c, "SELECT COUNT(*) AS total FROM referrals WHERE status='draft'")
            + _count(c, "SELECT COUNT(*) AS total FROM coding_suggestions WHERE approved=0")
        )
        c.execute("""SELECT 'soap_note' AS record_type, id AS record_id, patient_id,
                            created_at, 'pending_clinician_review' AS status
                     FROM soap_notes WHERE approved=0
                     UNION ALL
                     SELECT 'referral', id, patient_id, created_at, 'pending_clinician_review'
                     FROM referrals WHERE status='draft'
                     UNION ALL
                     SELECT 'coding_suggestion', id, patient_id, created_at, 'pending_clinician_review'
                     FROM coding_suggestions WHERE approved=0
                     ORDER BY created_at DESC LIMIT %s""", (limit,))
        pending_review = [dict(row) for row in c.fetchall()]

        c.execute("""SELECT agent_id, action, patient_id, created_at
                     FROM context_audit_log
                     ORDER BY created_at DESC LIMIT %s""", (limit,))
        context_access = [dict(row) for row in c.fetchall()]

        c.execute("""SELECT event_type, agents_run, summary, patient_id, created_at
                     FROM orchestrator_events
                     ORDER BY created_at DESC LIMIT %s""", (limit,))
        orchestrator_events = [dict(row) for row in c.fetchall()]
    finally:
        conn.close()

    return {
        "agent_id": "A33",
        "pending_review_count": pending_total,
        "pending_review": pending_review,
        "context_access": context_access,
        "orchestrator_events": orchestrator_events,
        "scope_note": (
            "This report checks application review queues and recorded agent/context events. "
            "It is not a legal compliance certification or a complete log of every database access."
        ),
    }


def _count(cursor, query: str, params: tuple = ()) -> int:
    cursor.execute(query, params)
    row = cursor.fetchone()
    return int(row["total"] if row else 0)


def _is_upcoming(value: str) -> bool:
    try:
        scheduled = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False
    now = datetime.now(scheduled.tzinfo) if scheduled.tzinfo else datetime.now()
    return scheduled >= now


@monitored("A34")
def operations_analytics() -> Dict[str, Any]:
    since = (datetime.utcnow() - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    conn = get_conn()
    try:
        c = conn.cursor()
        metrics = {
            "registered_patients": _count(c, "SELECT COUNT(*) AS total FROM patients"),
            "patients_registered_last_30_days": _count(
                c, "SELECT COUNT(*) AS total FROM patients WHERE created_at >= %s", (since,)
            ),
            "exam_findings_last_30_days": _count(
                c, "SELECT COUNT(*) AS total FROM exam_findings WHERE updated_at >= %s", (since,)
            ),
            "open_care_gaps": _count(c, "SELECT COUNT(*) AS total FROM care_gaps WHERE status='open'"),
            "active_medications": _count(c, "SELECT COUNT(*) AS total FROM medications WHERE active=1"),
            "pending_soap_notes": _count(c, "SELECT COUNT(*) AS total FROM soap_notes WHERE approved=0"),
            "draft_referrals": _count(c, "SELECT COUNT(*) AS total FROM referrals WHERE status='draft'"),
            "pending_coding_suggestions": _count(
                c, "SELECT COUNT(*) AS total FROM coding_suggestions WHERE approved=0"
            ),
            "agent_calls_last_30_days": _count(
                c, "SELECT COUNT(*) AS total FROM agent_health_log WHERE created_at >= %s", (since,)
            ),
            "agent_errors_last_30_days": _count(
                c, "SELECT COUNT(*) AS total FROM agent_health_log WHERE status='error' AND created_at >= %s",
                (since,),
            ),
            "scheduled_video_sessions": _count(
                c, "SELECT COUNT(*) AS total FROM video_sessions WHERE status='scheduled'"
            ),
        }
    finally:
        conn.close()

    return {
        "agent_id": "A34",
        "window_days": 30,
        "generated_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "metrics": metrics,
        "scope_note": "Aggregated clinic operations only; no diagnoses or treatment recommendations.",
    }
