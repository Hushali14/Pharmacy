from __future__ import annotations
"""
A09 — Clinical Scribe Agent (CareFlow MVP registry) — COMPLETING A PARTIAL AGENT

Before this file: exam_parser.py already turned spoken dictation into
structured exam_findings rows (great — that's the hard NLP part done). What
was missing is CareFlow's actual spec for A09: "Real-time voice-to-SOAP
note transcription... Clinician reviews before saving" — i.e. a proper
SOAP-structured clinical note, not just a table of raw field values.

This agent assembles a SOAP (Subjective / Objective / Assessment / Plan)
note FROM the data already collected by other agents (history, symptoms,
exam findings) — it does not collect anything new. It is saved with
ai_generated=1, approved=0 and MUST be approved by the doctor
(routers/exam.py exposes the approve step) before being treated as the
official visit note — the same human-in-the-loop gate as every other
clinical-content agent here.
"""
import httpx
from typing import Dict
from config import GROQ_API_KEY
from models.database import (get_patient, get_clinical_history, get_symptoms,
                              get_exam_findings, save_soap_note)

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"

SYSTEM_PROMPT = """You are the CLINICAL SCRIBE AGENT for an ophthalmology clinic.
Given a patient's chief complaint/history, reported symptoms, and recorded exam
findings, write a concise clinical note in strict SOAP format. Return ONLY
valid JSON with keys "subjective", "objective", "assessment", "plan" — each a
short paragraph (2-5 sentences). Use only the information given — never
invent findings. Assessment should describe patterns/observations, not a
certain diagnosis (that's the doctor's call). This note is a DRAFT for the
doctor to review, edit, and approve — do not claim it is final."""


def _fallback_note(history: dict, symptoms: dict, findings: list) -> Dict:
    subjective = f"Chief complaint: {history.get('chief_complaint', 'not recorded')}. " \
                 f"Reported symptoms: {', '.join(k for k, v in (symptoms or {}).items() if str(v).lower() == 'yes') or 'none flagged'}."
    objective = "; ".join(f"{f['field_name']}: R={f.get('right_value','')} L={f.get('left_value','')}"
                          for f in findings[:15]) or "No exam findings recorded yet."
    return {
        "subjective": subjective,
        "objective": objective,
        "assessment": "(AI unavailable — please complete assessment manually.)",
        "plan": "(AI unavailable — please complete plan manually.)",
    }


async def generate_soap_note(patient_id: int) -> Dict:
    patient = get_patient(patient_id)
    if not patient:
        return {"error": "patient not found"}
    history = get_clinical_history(patient_id) or {}
    symptoms = get_symptoms(patient_id) or {}
    findings = get_exam_findings(patient_id) or []

    note = None
    if GROQ_API_KEY and GROQ_API_KEY.strip() not in ("", "your_groq_api_key_here"):
        import json
        user_msg = (
            f"History: {history}\nSymptoms: {symptoms}\n"
            f"Exam findings: {[{'field': f['field_name'], 'R': f.get('right_value',''), 'L': f.get('left_value','')} for f in findings]}"
        )
        payload = {
            "model": MODEL,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": user_msg}],
            "temperature": 0.2, "max_tokens": 500,
            "response_format": {"type": "json_object"},
        }
        headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=25) as client:
                resp = await client.post(GROQ_URL, json=payload, headers=headers)
                resp.raise_for_status()
                raw = resp.json()["choices"][0]["message"]["content"]
                note = json.loads(raw)
        except Exception as e:
            print(f"❌ Clinical Scribe (SOAP) failed, using fallback: {e}")

    if not note:
        note = _fallback_note(history, symptoms, findings)

    note_id = save_soap_note(patient_id, note.get("subjective", ""), note.get("objective", ""),
                              note.get("assessment", ""), note.get("plan", ""))
    return {"note_id": note_id, "status": "draft_pending_approval", **note}
