from __future__ import annotations
"""
A01 — Receptionist Agent (CareFlow MVP registry) — COMPLETING A PARTIAL AGENT

Before this file: booking existed (Module 5 in ai_engine.py) but there was
no general-purpose "front desk" chat -- clinic hours, what to bring, wait
time, general FAQs. CareFlow spec: "24/7 appointment booking, clinic info,
wait times, multilingual triage routing, FAQs."

This agent answers FAQs from a fixed clinic-fact sheet (never invents clinic
policy) and hands off anything it can't answer to a human via A42 (soft
tier -- no rush, just needs a person to reply).
"""
import httpx
from typing import Dict
from config import GROQ_API_KEY
from models.ai_engine import CLINIC_CONTEXT

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"

CLINIC_FACTS = """
- Clinic hours: Mon-Sat, 10:00 AM - 6:00 PM (closed Sundays and public holidays -- confirm with the clinic for exact holiday dates).
- What to bring: any previous prescriptions/glasses, past eye reports, and the child's vaccination card if this is a first visit.
- Typical wait time: appointments are seen roughly on schedule; walk-ins may wait 30-60 minutes depending on the day.
- Dilated exams: patients should avoid driving themselves home afterwards if pupils are dilated; vision may be blurry for a few hours.
- Location & contact: please confirm directly with the clinic front desk (this agent does not have live access to the clinic's address/phone list).
"""

SYSTEM_PROMPT = f"""{CLINIC_CONTEXT}
You are the RECEPTIONIST AGENT -- the first point of contact, available 24/7.
You answer general questions about the clinic using ONLY the facts below.
You are warm, brief (2-4 sentences), and never invent clinic policy, prices,
or medical advice. If the question is clinical (about symptoms/diagnosis),
say that's for the doctor and the Symptom Checker/booking flow can help them
get seen. If you don't know the answer, say so plainly and suggest the
clinic front desk can confirm by phone.

Known clinic facts:
{CLINIC_FACTS}
"""


async def answer_faq(question: str, language: str = "en") -> Dict:
    if not GROQ_API_KEY or GROQ_API_KEY.strip() in ("", "your_groq_api_key_here"):
        return {
            "answer": "I can't reach the AI service right now, but the clinic is open "
                      "Mon-Sat, 10 AM-6 PM. For anything specific, please call the clinic directly.",
            "handoff": False,
        }
    lang_note = "" if language == "en" else f"\nRespond in {language}."
    payload = {
        "model": MODEL,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT + lang_note},
                     {"role": "user", "content": question}],
        "temperature": 0.4, "max_tokens": 200,
    }
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.post(GROQ_URL, json=payload, headers=headers)
            resp.raise_for_status()
            answer = resp.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print(f"❌ Receptionist Agent failed: {e}")
        return {"answer": "Sorry, I'm having trouble right now. Please try again shortly "
                          "or contact the clinic directly.", "handoff": False}

    needs_handoff = any(w in answer.lower() for w in ("i don't know", "not sure", "can't confirm", "unable to"))
    return {"answer": answer, "handoff": needs_handoff}
