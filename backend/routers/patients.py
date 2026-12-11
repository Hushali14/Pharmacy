from __future__ import annotations
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, field_validator
from typing import Optional
from datetime import date
from models.database import (save_patient, save_message, get_history,
                              get_patient, get_all_patients, advance_module,
                              get_progress, set_progress,
                              save_consent_field, save_history_field,
                              save_symptom_field, save_appointment_field,
                              get_consent, get_appointment, compute_age_years,
                              update_patient_language, get_patients_by_user)
from models.database import get_video_sessions, schedule_video_session
from models.ai_engine import (ask_groq, FLOWS, EDUCATION_POINTS, EDUCATION_INTRO,
                               EDUCATION_PROMPT_QUESTIONS, is_ending_reply, education_closing,
                               is_clarification_request, explain_field, humanize_ack)
from models.language_utils import (detect_language, validate_child_age,
                                    parse_yes_no, parse_choice, validate_free_text,
                                    validate_name, validate_indian_mobile, validate_aadhaar)
from models.pdf_reports import generate_registration_pdf, generate_appointment_pdf

router = APIRouter(prefix="/patients", tags=["Patients"])

_SAVERS = {
    "consent": save_consent_field,
    "clinical_history": save_history_field,
    "symptoms": save_symptom_field,
    "appointments": save_appointment_field,
}

_GUARDIAN_RELATIONS = {"Self", "Father", "Mother", "Both", "Other"}

_CLARIFICATION_FALLBACK = {
    "en": "No worries — just answer in your own words as best you can, or type 'skip' if you're not sure.",
    "hi": "कोई बात नहीं — अपने शब्दों में जितना समझ आए उतना बताएं, या पक्का न हों तो 'skip' लिखें।",
    "hinglish": "Koi baat nahi — apne shabdon mein jitna samajh aaye utna batao, ya pakka na ho to 'skip' likho."
}

# Meaningless acknowledgments that are NOT valid answers to any free-text
# question — deliberately does NOT include "no"/"none"/"nahi" etc, since
# those genuinely ARE the correct answer for several History questions
# ("type 'no' if none"). This only catches filler words that never answer
# anything, regardless of which question was asked.
_NON_ANSWER_FILLERS = {
    "ok", "okay", "k", "kk", "okk", "achha", "acha", "accha", "theek", "thik",
    "theek hai", "thik hai", "fine", "hmm", "hm", "haan haan", "ठीक", "ठीक है",
    "अच्छा", "ओके", "हम्म",
}

def _is_non_answer_filler(text: str) -> bool:
    return (text or "").strip().lower() in _NON_ANSWER_FILLERS

class RegisterChild(BaseModel):
    child_name:        str
    child_dob:          str            # required — 'YYYY-MM-DD', either picked from a calendar or computed client-side from a typed age; age is derived from this, never asked separately
    child_sex:         Optional[str] = None
    guardian_name:     str
    guardian_relation: str = "Other"
    phone:             str
    address:           Optional[str] = None
    aadhaar_number:    Optional[str] = None   # optional — 12 digits, validated below if provided
    language:          str = "en"
    user_id:           Optional[int] = None

    @field_validator("guardian_relation")
    @classmethod
    def relation_check(cls, v):
        if v not in _GUARDIAN_RELATIONS:
            raise ValueError(f"guardian_relation must be one of {_GUARDIAN_RELATIONS}")
        return v

class ChatMsg(BaseModel):
    patient_id: int
    message:    str
    language:   str = "en"
    module:     int = 1
    user_contact:      Optional[str] = None   # logged-in user's email/phone, if any
    user_contact_type: Optional[str] = None   # "email" or "phone"

class DetectLang(BaseModel):
    text: str

class AgeCheck(BaseModel):
    age_years: int

class NameCheck(BaseModel):
    text: str
    field_label: str = "Name"

class PhoneCheck(BaseModel):
    text: str

class AdvanceModule(BaseModel):
    patient_id: int
    module:     int

class SetLanguage(BaseModel):
    patient_id: int
    language:   str

class ConsentMulti(BaseModel):
    patient_id:       int
    data_consent:     bool = False
    photo_consent:    bool = False
    research_consent: bool = False
    language:         str = "en"

class HumanizeRequest(BaseModel):
    text:     str
    language: str = "en"

class VideoScheduleRequest(BaseModel):
    patient_id: int
    requested_at: str

@router.get("/by-user/{user_id}")
async def get_by_user(user_id: int):
    """Used right after login to check 'has this account already registered
    a patient?' — so a returning user sees their existing registration
    (and can download its report) instead of being walked through the
    registration chat again from scratch."""
    patients = get_patients_by_user(user_id)
    if not patients:
        return {"has_registration": False}
    latest = patients[0]
    return {
        "has_registration": True,
        "patient": latest,
        "current_module": latest.get("current_module", 1),
        "all_patients": patients,
    }

@router.get("/{patient_id}/video-sessions")
async def patient_video_sessions(patient_id: int):
    if not get_patient(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    return get_video_sessions(patient_id)

@router.post("/{patient_id}/video-sessions")
async def patient_schedule_video(patient_id: int, data: VideoScheduleRequest):
    if patient_id != data.patient_id or not get_patient(patient_id):
        raise HTTPException(status_code=404, detail="Patient not found")
    try:
        return schedule_video_session(patient_id, data.requested_at)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/register")
async def register(data: RegisterChild):
    # DOB -> age (server-side, single source of truth — never asked as a separate field)
    try:
        y, m, d = (int(p) for p in data.child_dob.split("-"))
        dob = date(y, m, d)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="Invalid date of birth format.")
    if dob > date.today():
        raise HTTPException(status_code=400, detail="Date of birth cannot be in the future.")
    age_years = compute_age_years(data.child_dob)
    valid, err = validate_child_age(age_years)
    if not valid:
        raise HTTPException(status_code=400, detail=err)

    # Strict name checks (>= 2 letters, not purely numeric/symbols)
    ok, err = validate_name(data.child_name, "Child's name")
    if not ok: raise HTTPException(status_code=400, detail=err)
    ok, err = validate_name(data.guardian_name, "Guardian's name")
    if not ok: raise HTTPException(status_code=400, detail=err)

    # Strict phone check (exactly 10 digits, valid Indian mobile prefix)
    ok, err, clean_phone = validate_indian_mobile(data.phone)
    if not ok: raise HTTPException(status_code=400, detail=err)

    # Aadhaar is optional — only validated if the patient actually provided one
    clean_aadhaar = None
    if data.aadhaar_number and data.aadhaar_number.strip():
        ok, err, clean_aadhaar = validate_aadhaar(data.aadhaar_number)
        if not ok: raise HTTPException(status_code=400, detail=err)

    try:
        pid = save_patient(
            child_name=data.child_name.strip(),
            child_age_years=age_years,
            child_age_months=0,
            guardian_name=data.guardian_name.strip(),
            phone=clean_phone,
            child_dob=data.child_dob,
            child_sex=data.child_sex,
            guardian_relation=data.guardian_relation,
            address=None if (data.address or "").lower() in ("skip", "") else data.address,
            language=data.language,
            user_id=data.user_id,
            aadhaar_number=clean_aadhaar,
        )
        greeting = await ask_groq(
            [{"role": "user", "content": f"Child registered: {data.child_name}, {age_years} years."}],
            language=data.language, module=1
        )
        save_message(pid, "assistant", greeting, data.language, module=1)
        return {"patient_id": pid, "greeting": greeting}
    except Exception as e:
        import traceback; traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/set-language")
async def set_language(data: SetLanguage):
    """Persists a language switch made from the menu mid-session, so it
    survives reloads and the admin panel / PDFs reflect the current choice —
    not just whatever was picked once at registration."""
    patient = get_patient(data.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    if data.language not in ("en", "hi", "hinglish"):
        raise HTTPException(status_code=400, detail="Unsupported language")
    update_patient_language(data.patient_id, data.language)
    return {"patient_id": data.patient_id, "language": data.language}


@router.post("/humanize")
async def humanize(data: HumanizeRequest):
    """Standalone endpoint for the client-side Registration flow (Module 1),
    which doesn't have a patient_id yet. Modules 2/3/5 get this inline inside
    /chat instead, since they already have full request context there."""
    ack = await humanize_ack(data.text, data.language)
    return {"ack": ack}


def _effective_steps(module: int, collected: dict):
    """Steps for this module with any skip_if-conditioned steps filtered out,
    based on data already collected this session."""
    steps = FLOWS[module]["steps"]
    return [s for s in steps if "skip_if" not in s or not s["skip_if"](collected)]


def _collected_so_far(patient_id: int, module: int, step_index: int) -> dict:
    """Rebuild {field: True} for steps already answered — only visit_type
    matters for skip_if logic right now, read straight from DB."""
    from models.database import get_conn
    conn = get_conn(); c = conn.cursor()
    table = FLOWS[module]["table"]
    c.execute(f"SELECT * FROM {table} WHERE patient_id=%s", (patient_id,))
    row = c.fetchone(); conn.close()
    return dict(row) if row else {}


@router.post("/consent-multi")
async def consent_multi(data: ConsentMulti):
    """Saves all three consents from one checkbox screen at once (instead of
    asking data/photo/research consent as three sequential yes/no
    questions), then advances the patient straight to Module 3 (History)."""
    patient = get_patient(data.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    lang = data.language or patient.get("language", "en")

    save_consent_field(data.patient_id, "data_consent", data.data_consent)
    save_consent_field(data.patient_id, "photo_consent", data.photo_consent)
    save_consent_field(data.patient_id, "research_consent", data.research_consent)

    consent_reply = {
        "en": "Thank you. Your consent choices have been recorded.",
        "hi": "धन्यवाद। आपकी सहमति दर्ज कर ली गई है।",
        "hinglish": "Shukriya. Aapki consent choices record ho gayi hain.",
    }.get(lang, "Thank you. Your consent choices have been recorded.")
    save_message(data.patient_id, "assistant", consent_reply, lang, module=2)

    advance_module(data.patient_id, 3)
    set_progress(data.patient_id, 3, 0)
    history_flow = FLOWS[3]
    first_q = history_flow["steps"][0]["q"].get(lang, history_flow["steps"][0]["q"]["en"])
    save_message(data.patient_id, "assistant", first_q, lang, module=3)

    return {
        "consent_reply": consent_reply,
        "next_module_greeting": first_q,
        "field": history_flow["steps"][0]["field"],
    }


@router.post("/advance-module")
async def advance(data: AdvanceModule):
    patient = get_patient(data.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    lang = patient.get("language", "en")
    advance_module(data.patient_id, data.module)
    set_progress(data.patient_id, data.module, 0)

    if data.module in FLOWS:
        flow = FLOWS[data.module]
        first_q = flow["steps"][0]["q"].get(lang, flow["steps"][0]["q"]["en"])
        if data.module == 2:
            # Consent is now a single multi-select checkbox screen (handled
            # entirely on the frontend + /consent-multi below) instead of
            # three sequential yes/no questions — just show the intro.
            greeting = flow["intro"].get(lang, flow["intro"]["en"])
        else:
            # Modules 3/5 always follow a previous module's "complete" message,
            # which already announced the transition — showing the intro again
            # here just repeats it. Ask the first question directly instead.
            greeting = first_q
    elif data.module == 6:
        points = EDUCATION_POINTS.get(lang, EDUCATION_POINTS["en"])
        bullet_text = "\n".join(f"• {p}" for p in points)
        intro = EDUCATION_INTRO.get(lang, EDUCATION_INTRO["en"])
        q = EDUCATION_PROMPT_QUESTIONS.get(lang, EDUCATION_PROMPT_QUESTIONS["en"])
        greeting = f"{intro}\n\n{bullet_text}\n\n{q}"
    else:
        greeting = await ask_groq(
            [{"role": "user", "content": "Starting this module now."}],
            language=lang, module=data.module
        )

    save_message(data.patient_id, "assistant", greeting, lang, module=data.module)
    if data.module == 2:
        field = "all_consents"
    else:
        field = FLOWS[data.module]["steps"][0]["field"] if data.module in FLOWS else None
    return {"module": data.module, "greeting": greeting, "completed": False, "field": field}


@router.post("/chat")
async def chat(data: ChatMsg):
    patient = get_patient(data.patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    lang = data.language or patient.get("language") or "en"
    module = data.module
    save_message(data.patient_id, "user", data.message, lang, module=module)

    # ── Modules 2, 3, 5: deterministic, validated, backend-driven flow ─────
    if module in FLOWS:
        flow = FLOWS[module]
        step_idx = get_progress(data.patient_id, module)
        collected = _collected_so_far(data.patient_id, module, step_idx)
        steps = _effective_steps(module, collected)

        if step_idx >= len(steps):
            # Shouldn't normally happen — module already complete
            reply = flow["complete"].get(lang, flow["complete"]["en"])
            save_message(data.patient_id, "assistant", reply, lang, module=module)
            return {"reply": reply, "completed": True}

        step = steps[step_idx]

        # ── Clarification check — before validation, on every step type ────
        # If the parent is asking what a term/question means (e.g. "what is
        # diplopia?", "LSCS ka matlab?") rather than answering it, explain
        # the jargon (deterministic glossary, no LLM call) and re-ask the
        # SAME question without advancing or saving anything as an answer.
        if is_clarification_request(data.message):
            explanation = explain_field(step["field"], lang)
            if not explanation:
                explanation = _CLARIFICATION_FALLBACK.get(lang, _CLARIFICATION_FALLBACK["en"])
            reply = f"{explanation}\n\n{step['q'].get(lang, step['q']['en'])}"
            save_message(data.patient_id, "assistant", reply, lang, module=module)
            return {"reply": reply, "completed": False}

        # Validate the answer server-side, based on step type
        if step["type"] == "yesno":
            ok, value = parse_yes_no(data.message)
            if not ok:
                err = {"en": "Please answer Yes or No.", "hi": "कृपया हाँ या नहीं में जवाब दें।",
                       "hinglish": "Please Haan ya Nahi mein jawab do."}
                reply = f"{err.get(lang, err['en'])}\n\n{step['q'].get(lang, step['q']['en'])}"
                save_message(data.patient_id, "assistant", reply, lang, module=module)
                return {"reply": reply, "completed": False}
            stored_value = value

        elif step["type"] == "choice":
            ok, value = parse_choice(data.message, step["options"])
            if not ok:
                err = {"en": "Sorry, I didn't understand. Please choose one of the given options.",
                       "hi": "माफ़ कीजिए, समझ नहीं आया। कृपया दिए गए विकल्पों में से चुनें।",
                       "hinglish": "Sorry, samajh nahi aaya. Diye gaye options mein se choose karo."}
                reply = f"{err.get(lang, err['en'])}\n\n{step['q'].get(lang, step['q']['en'])}"
                save_message(data.patient_id, "assistant", reply, lang, module=module)
                return {"reply": reply, "completed": False}
            stored_value = value

        else:  # free text
            if _is_non_answer_filler(data.message):
                err = {
                    "en": "That doesn't quite answer the question — please describe it, or type 'no'/'none' if it doesn't apply.",
                    "hi": "यह सवाल का सही जवाब नहीं लगा — कृपया विस्तार से बताएं, या अगर लागू नहीं होता तो 'no' लिखें।",
                    "hinglish": "Yeh sawaal ka sahi jawab nahi laga — kripya thoda detail mein batao, ya agar applicable nahi to 'no' likho."
                }
                reply = f"{err.get(lang, err['en'])}\n\n{step['q'].get(lang, step['q']['en'])}"
                save_message(data.patient_id, "assistant", reply, lang, module=module)
                return {"reply": reply, "completed": False}
            ok, err_msg = validate_free_text(data.message)
            if not ok:
                reply = f"{err_msg}\n\n{step['q'].get(lang, step['q']['en'])}"
                save_message(data.patient_id, "assistant", reply, lang, module=module)
                return {"reply": reply, "completed": False}
            stored_value = data.message.strip()

        # Persist into the correct structured table
        saver = _SAVERS[flow["table"]]
        saver(data.patient_id, step["field"], stored_value)
        if "also_save_as" in step:
            saver(data.patient_id, step["also_save_as"], stored_value)

        # Recompute effective steps now that this answer may affect skip_if logic
        collected = _collected_so_far(data.patient_id, module, step_idx)
        steps = _effective_steps(module, collected)
        next_idx = step_idx + 1
        set_progress(data.patient_id, module, next_idx)

        if next_idx < len(steps):
            next_q = steps[next_idx]["q"].get(lang, steps[next_idx]["q"]["en"])
            ack = await humanize_ack(str(stored_value), lang)
            reply = f"{ack}\n\n{next_q}" if ack else next_q
            save_message(data.patient_id, "assistant", reply, lang, module=module)
            return {"reply": reply, "completed": False, "field": steps[next_idx]["field"]}
        else:
            reply = flow["complete"].get(lang, flow["complete"]["en"])
            save_message(data.patient_id, "assistant", reply, lang, module=module)
            if module == 5:
                appt = get_appointment(data.patient_id)
                if data.user_contact_type == "email" and data.user_contact:
                    from models.notify import send_booking_confirmation_email
                    details = ", ".join(f"{k}: {v}" for k, v in (appt or {}).items()
                                         if k not in ("id", "patient_id") and v)
                    send_booking_confirmation_email(data.user_contact, patient.get("child_name", ""), details)
                # A08 — Appointment Reminder Agent: schedule the 48h/24h/2h
                # + follow-up reminder slots now that a visit time exists.
                # preferred_datetime is free-text from the conversational
                # flow, so a parse failure here must never break booking.
                if appt and appt.get("preferred_datetime"):
                    try:
                        from dateutil import parser as _dtparser
                        from models.database import create_reminders_for_appointment
                        appt_dt = _dtparser.parse(appt["preferred_datetime"], fuzzy=True)
                        create_reminders_for_appointment(data.patient_id, appt["id"], appt_dt)
                    except Exception as e:
                        print(f"⚠️  Could not schedule reminders for appointment {appt.get('id')}: {e}")

                # A39 Master Orchestrator: onboarding (Modules 1-5) is now
                # fully complete — run A12's initial care-gap scan (catches
                # e.g. missing consent) without anyone needing to check manually.
                from models.orchestrator import handle_event
                await handle_event("patient_registered", data.patient_id)
            return {"reply": reply, "completed": True}

    # ── Module 6: fixed education content already sent by advance-module;
    #    this endpoint only handles the free-form Q&A that follows ─────────
    if module == 6:
        if is_ending_reply(data.message):
            reply = education_closing(patient.get("child_name"), lang)
            save_message(data.patient_id, "assistant", reply, lang, module=module)
            return {"reply": reply, "completed": True}

        history = get_history(data.patient_id, module=module)
        reply = await ask_groq(history, language=lang, module=module)
        save_message(data.patient_id, "assistant", reply, lang, module=module)
        return {"reply": reply, "completed": False}

    # ── Fallback (module 1 shouldn't normally hit /chat — handled client-side) ─
    history = get_history(data.patient_id, module=module)
    reply = await ask_groq(history, language=lang, module=module)
    save_message(data.patient_id, "assistant", reply, lang, module=module)
    return {"reply": reply, "completed": False}


@router.post("/validate-age")
async def validate_age(data: AgeCheck):
    valid, msg = validate_child_age(data.age_years)
    return {"valid": valid, "message": msg}

@router.post("/validate-name")
async def validate_name_endpoint(data: NameCheck):
    valid, msg = validate_name(data.text, data.field_label)
    return {"valid": valid, "message": msg}

@router.post("/validate-phone")
async def validate_phone_endpoint(data: PhoneCheck):
    valid, msg, clean = validate_indian_mobile(data.text)
    return {"valid": valid, "message": msg, "clean": clean}

@router.post("/validate-aadhaar")
async def validate_aadhaar_endpoint(data: PhoneCheck):
    valid, msg, clean = validate_aadhaar(data.text)
    return {"valid": valid, "message": msg, "clean": clean}

@router.post("/detect-language")
async def detect_lang(data: DetectLang):
    return {"language": detect_language(data.text)}

@router.get("/list")
async def list_patients():
    return get_all_patients()

@router.get("/{patient_id}")
async def get_patient_detail(patient_id: int):
    p = get_patient(patient_id)
    if not p: raise HTTPException(status_code=404, detail="Patient not found")
    return p

@router.get("/{patient_id}/history")
async def conversation_history(patient_id: int, module: Optional[int] = None):
    return get_history(patient_id, module=module)

@router.get("/{patient_id}/report/registration")
async def registration_report(patient_id: int):
    patient = get_patient(patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    consent = get_consent(patient_id)
    pdf_bytes = generate_registration_pdf(patient, consent)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="registration_{patient_id}.pdf"'}
    )

@router.get("/{patient_id}/report/appointment")
async def appointment_report(patient_id: int):
    patient = get_patient(patient_id)
    if not patient:
        raise HTTPException(status_code=404, detail="Patient not found")
    appointment = get_appointment(patient_id)
    pdf_bytes = generate_appointment_pdf(patient, appointment)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="appointment_{patient_id}.pdf"'}
    )