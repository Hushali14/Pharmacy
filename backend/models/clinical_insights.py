from __future__ import annotations
"""
A10 — Clinical Insights Agent (CareFlow MVP registry)

Advisory agent — surfaces relevant ophthalmology clinical guideline context
and differential considerations for the doctor during a consultation. It
never prescribes or diagnoses; every response ends with a prompt to exercise
clinical judgment, and every call is logged for the clinical-governance
guardrail ("all AI outputs that inform clinical decisions are reviewed by
the clinician; agent scope boundaries reviewed quarterly").

This is a lightweight, curated-knowledge RAG substitute (a small
ophthalmology snippet set instead of a full vector store) — appropriate
for a single-clinic MVP; a real pgvector/knowledge-base RAG layer is a
drop-in swap of `_relevant_snippets()` later.
"""
import httpx
from typing import Dict, List
from config import GROQ_API_KEY
from models.database import get_exam_findings, log_clinical_insight

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = "openai/gpt-oss-120b"

# Curated ophthalmology reference snippets — the "knowledge base" this
# agent retrieves from. Scoped to the clinic's actual sub-specialty
# (neuro-ophthalmology / strabismus / squint) rather than general medicine.
KNOWLEDGE_SNIPPETS = [
    "Elevated IOP (>21 mmHg) with an increased cup:disc ratio warrants glaucoma "
    "screening — visual field testing and repeat tonometry are typical next steps.",
    "New-onset diplopia with restricted extraocular movement in a child should "
    "prompt consideration of cranial nerve palsy, orbital pathology, or myasthenia — "
    "neuro-ophthalmology referral is often appropriate if it persists.",
    "Esotropia presenting before age 6 months is commonly classified as infantile "
    "esotropia; surgical timing is typically considered between 6-18 months for "
    "best binocular outcome, per common strabismus management guidance.",
    "Reduced near point of convergence (NPC) with normal distance alignment is "
    "characteristic of convergence insufficiency; vision therapy/orthoptic exercises "
    "are a standard first-line conservative approach.",
    "Papilledema (bilateral optic disc swelling) in a child is a red flag for raised "
    "intracranial pressure and typically warrants urgent neuroimaging referral.",
    "Amblyopia treatment (patching/atropine penalization) is most effective when "
    "started early; treatment responsiveness generally declines with age, especially "
    "past the critical visual development window.",
    "Nystagmus with a preferred head posture / null point suggests the child may be "
    "using head turn to reduce oscillation and optimize visual acuity — relevant to "
    "surgical planning if considered.",
]

SYSTEM_PROMPT = f"""You are the CLINICAL INSIGHTS AGENT for an ophthalmologist
(neuro-ophthalmology / strabismus sub-specialty). You are ADVISORY ONLY — you never
diagnose or prescribe. You surface relevant clinical guideline context and
differential considerations based on the patient's chief complaint / exam findings,
to help the doctor's own judgment, not replace it.

Reference knowledge you may draw on (use only what's relevant, don't force all of it in):
{chr(10).join(f"- {s}" for s in KNOWLEDGE_SNIPPETS)}

Rules:
- Keep the response short (3-6 bullet-style sentences max), doctor-facing, clinical
  register (not patient-facing language).
- Every response MUST end with an explicit line reminding the doctor to use their own
  clinical judgment — this is context, not a recommendation.
- If the findings don't clearly map to anything in your knowledge, say so briefly
  rather than inventing clinical claims.
- Never state a diagnosis as fact. Frame everything as "consider", "may warrant",
  "is associated with".
"""


def _findings_summary(patient_id: int) -> str:
    findings = get_exam_findings(patient_id)
    if not findings:
        return "(no exam findings recorded yet)"
    lines = []
    for f in findings[:25]:
        r, l = f.get("right_value", ""), f.get("left_value", "")
        parts = [p for p in (f"R: {r}" if r else "", f"L: {l}" if l else "") if p]
        lines.append(f"- {f['field_name']}: {', '.join(parts) if parts else '(noted)'}")
    return "\n".join(lines)


async def get_clinical_insights(patient_id: int, doctor_query: str = "") -> Dict:
    """doctor_query is optional free text (e.g. chief complaint or a specific
    question); if omitted, the agent works purely from recorded exam findings."""
    fallback = {
        "insight": "Clinical Insights is currently unavailable (AI not configured) — "
                    "please rely on your own clinical assessment.",
        "logged": False,
    }
    if not GROQ_API_KEY or GROQ_API_KEY.strip() in ("", "your_groq_api_key_here"):
        return fallback

    findings_text = _findings_summary(patient_id)
    user_msg = (
        f"Recorded exam findings for this patient:\n{findings_text}\n\n"
        f"Doctor's question / focus (if any): {doctor_query or '(none — general context on the findings above)'}"
    )

    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        "temperature": 0.3,
        "max_tokens": 400,
    }
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.post(GROQ_URL, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            insight = data["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print(f"❌ Clinical Insights Agent failed: {e}")
        return fallback

    log_clinical_insight(patient_id, doctor_query or "(general)", insight)
    return {"insight": insight, "logged": True}
