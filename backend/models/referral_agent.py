from __future__ import annotations
"""
A11 — Referral Drafting Agent (CareFlow MVP registry) — NEW

"Drafts referral letters from clinical context, finds appropriate
specialists, tracks referral status, follows up" (CareFlow spec).

Guardrail: this agent NEVER sends a referral on its own. It only produces a
draft letter which is saved with status='draft' and MUST be reviewed +
approved by the doctor (routers/referrals.py exposes the approve step)
before anything leaves the clinic -- CareFlow's human-in-the-loop mandate.

Uses the clinic's Groq LLM connection (same one Clinical Insights/Scribe
use) to turn structured context into fluent prose; falls back to a plain
template if the AI isn't configured, so the feature still works offline.
"""
import httpx
from typing import Dict
from config import GROQ_API_KEY
from models.database import (get_patient, get_exam_findings, get_clinical_history,
                              create_referral, get_referrals, update_referral)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"

SYSTEM_PROMPT = """You are the REFERRAL DRAFTING AGENT for NeuroVista Eye Care
(Dr. Trupti Kadam Lambat, neuro-ophthalmologist). Draft a short, professional
referral letter from a treating eye doctor to another specialist, using ONLY
the clinical details given to you. Do not invent findings. Keep it under 180
words: greeting, one-line reason for referral, 2-4 bullet relevant findings,
a polite request for the specialist's assessment, sign-off as
'Dr. Trupti Kadam Lambat, NeuroVista Eye Care'. This is a DRAFT the doctor
will review and edit before it is sent -- do not claim it has already been sent."""


def _findings_text(patient_id: int) -> str:
    findings = get_exam_findings(patient_id)
    if not findings:
        return "(no exam findings recorded)"
    return "\n".join(
        f"- {f['field_name']}: R={f.get('right_value','')} L={f.get('left_value','')}"
        for f in findings[:20]
    )


def _fallback_letter(patient_name: str, specialist_type: str, reason: str, findings_text: str) -> str:
    return (
        f"To: {specialist_type}\n\n"
        f"Re: {patient_name}\n\n"
        f"I am referring the above patient for your assessment regarding: {reason}.\n\n"
        f"Relevant findings on file:\n{findings_text}\n\n"
        f"I would appreciate your review and any recommendations.\n\n"
        f"Kind regards,\nDr. Trupti Kadam Lambat\nNeuroVista Eye Care"
    )


async def draft_referral(patient_id: int, specialist_type: str, reason: str) -> Dict:
    patient = get_patient(patient_id)
    if not patient:
        return {"error": "patient not found"}
    patient_name = patient.get("child_name", "the patient")
    findings_text = _findings_text(patient_id)
    history = get_clinical_history(patient_id) or {}
    chief_complaint = history.get("chief_complaint", "")

    letter = None
    if GROQ_API_KEY and GROQ_API_KEY.strip() not in ("", "your_groq_api_key_here"):
        user_msg = (
            f"Patient: {patient_name}\nChief complaint: {chief_complaint}\n"
            f"Reason for referral: {reason}\nSpecialist type: {specialist_type}\n"
            f"Exam findings:\n{findings_text}"
        )
        payload = {
            "model": MODEL,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": user_msg}],
            "temperature": 0.3, "max_tokens": 350,
        }
        headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.post(GROQ_URL, json=payload, headers=headers)
                resp.raise_for_status()
                letter = resp.json()["choices"][0]["message"]["content"].strip()
        except Exception as e:
            print(f"❌ Referral Drafting Agent (AI) failed, using template fallback: {e}")

    if not letter:
        letter = _fallback_letter(patient_name, specialist_type, reason, findings_text)

    referral_id = create_referral(patient_id, specialist_type, reason, letter)
    return {"referral_id": referral_id, "status": "draft", "draft_letter": letter,
            "note": "Draft only — requires doctor review and approval before sending."}


def list_referrals(patient_id: int | None = None):
    return get_referrals(patient_id)


def approve_referral(referral_id: int, edited_letter: str | None = None):
    update_referral(referral_id, draft_letter=edited_letter, status="approved")
    return {"referral_id": referral_id, "status": "approved"}
