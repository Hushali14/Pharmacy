from __future__ import annotations
"""
A06 — Family Navigator Agent (CareFlow MVP registry) — COMPLETING A PARTIAL AGENT

Before this file: family members could only *view* a restricted record via
a share token (models.database.get_family_view). CareFlow spec: "guides
family carers on condition, care coordination, appointments, psychological
support resources" -- i.e. an ACTIVE guide, not just a read-only screen.

This agent adds two things on top of the existing family-share system:
  1. A proactive plain-language update, generated after a visit/exam, that
     explains what happened and what's next -- pushed to the family's email
     via the same Gmail relay other agents use.
  2. A Q&A entry point so a family member (using their share link) can ask
     a free-text question about the condition and get a plain-language,
     non-diagnostic answer, with anything clinical routed back to the doctor.
"""
import httpx
from typing import Dict
from config import GROQ_API_KEY
from models.ai_engine import CLINIC_CONTEXT
from models.database import get_family_view, get_patient_contact
from models import notify

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"

SYSTEM_PROMPT = f"""{CLINIC_CONTEXT}
You are the FAMILY NAVIGATOR AGENT. You speak with a family member/carer
(not the patient directly). Your job: explain the child's condition,
appointments, and care steps in warm, plain, non-technical language, and
help them feel supported and informed. You NEVER give a new diagnosis or
change a treatment plan -- you only explain what's already on file and
answer general condition/process questions. Any request for a new
assessment or medical decision should be gently redirected to booking a
consultation with Dr. Trupti Kadam Lambat.
Keep answers to 3-5 short sentences.
"""


async def generate_visit_summary(patient_id: int) -> Dict:
    """Called after a visit/exam is recorded -- produces a short
    family-friendly summary and emails it if a linked contact exists."""
    view = get_family_view(patient_id)
    if not view:
        return {"error": "no record found"}

    diag = view.get("diagnosis_summary") or {}
    appt = view.get("appointment") or {}
    fallback_summary = (
        f"Update for {view.get('patient_name', 'your child')}: "
        f"{('Findings noted: ' + str(diag)) if diag else 'The visit has been recorded.'} "
        f"{('Next visit: ' + str(appt.get('preferred_datetime'))) if appt else ''}"
    ).strip()

    summary = fallback_summary
    if GROQ_API_KEY and GROQ_API_KEY.strip() not in ("", "your_groq_api_key_here"):
        payload = {
            "model": MODEL,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": f"Write a short update for the family based on: "
                                                      f"diagnosis_summary={diag}, appointment={appt}"}],
            "temperature": 0.4, "max_tokens": 220,
        }
        headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.post(GROQ_URL, json=payload, headers=headers)
                resp.raise_for_status()
                summary = resp.json()["choices"][0]["message"]["content"].strip()
        except Exception as e:
            print(f"❌ Family Navigator (summary) failed, using fallback: {e}")

    contact = get_patient_contact(patient_id)
    emailed = False
    if contact and contact.get("contact_type") == "email":
        emailed = notify.send_family_update_email(contact["contact"], view.get("patient_name", "your child"), summary)

    return {"summary": summary, "emailed": emailed}


async def ask_family_question(patient_id: int, question: str) -> Dict:
    view = get_family_view(patient_id) or {}
    if not GROQ_API_KEY or GROQ_API_KEY.strip() in ("", "your_groq_api_key_here"):
        return {"answer": "I can't reach the AI service right now — please contact the clinic directly.",
                "handoff": True}

    payload = {
        "model": MODEL,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": f"Family record on file: {view}\n\nFamily member's question: {question}"}],
        "temperature": 0.4, "max_tokens": 250,
    }
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.post(GROQ_URL, json=payload, headers=headers)
            resp.raise_for_status()
            answer = resp.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print(f"❌ Family Navigator (Q&A) failed: {e}")
        return {"answer": "Sorry, I'm having trouble right now. Please contact the clinic directly.",
                "handoff": True}

    return {"answer": answer, "handoff": False}
