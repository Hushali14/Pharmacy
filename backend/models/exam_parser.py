from __future__ import annotations
import json
import httpx
from typing import List, Dict
from config import GROQ_API_KEY

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL    = "openai/gpt-oss-120b"  # Groq deprecated llama-3.3-70b-versatile (Aug 2026); this is their recommended replacement

# Reference vocabulary pulled from the clinic's Strabismus Evaluation Sheet —
# gives the model a consistent set of field names to map loose spoken
# phrasing onto, instead of inventing new field names for the same thing.
KNOWN_FIELDS = [
    "Vision Unaided Distance", "Vision Unaided Near", "Vision With Pinhole",
    "Vision Corrected", "Cycloplegic Refraction", "Power of Glasses",
    "Near Point of Convergence", "Near Point of Accommodation", "IPD",
    "Diplopia with Glasses", "Present Power of Glasses",
    "Lacrimal Sac Watering", "Lacrimal Sac Redness", "Lacrimal Sac Discharge",
    "Gonioscopy", "Colour Vision", "Intraocular Pressure", "Post Dilated IOP",
    "Head Posture", "Movements", "Inferior Oblique", "Superior Oblique",
    "Nystagmus", "Fixation", "Maddox Wing", "Maddox Rod",
    "PBCT Distance", "PBCT Near", "PBCT Near +3.0D", "PBCT Nine Positions of Gaze",
    "AC/A Ratio", "Fusional Amplitude Convergence", "Fusional Amplitude Divergence",
    "Stereopsis Distance", "Stereopsis Near", "Worth Four Dot Test",
    "Bagolini Test", "Randot Stereoacuity", "Lids", "Sclera", "Cornea",
    "Anterior Chamber", "Iris", "Pupil", "Lens", "Anterior Vitreous Cell",
    "Cup", "C:D Ratio", "Neuro Retinal Rim", "Colour of Disc", "Retina",
    "Macula", "Foveal Reflex",
    "Diagnosis",
]

SYSTEM_PROMPT = f"""You are a clinical scribe assistant for an eye doctor (ophthalmologist) dictating
strabismus/squint examination findings out loud during a patient exam, in a mix of Hindi and
English (Hinglish) or plain English.

Your job: extract every distinct clinical finding the doctor just said into structured JSON.
Each finding has a field name, and optionally a right-eye value and/or left-eye value (many
findings are single-eye or apply to both eyes equally — that's fine, leave the other side blank).

Known field vocabulary (map the doctor's loose phrasing onto the CLOSEST one of these — if truly
nothing fits, use your own short clinical field name instead):
{", ".join(KNOWN_FIELDS)}

Rules:
- "left ka 6/9 right ka 6/6" → two values for the same field (infer the field from context of the
  conversation, e.g. vision).
- If the doctor says only one number with no eye specified, but the conversation is clearly about
  one specific eye, use that eye; if genuinely ambiguous, put it in "right" and leave "left" blank
  and lower your confidence.
- Numbers like 6/6, 6/9, 6/12 etc. are visual acuity — keep them exactly as spoken (don't convert).
- Output ONLY valid JSON, no markdown, no commentary, in this exact shape:
{{
  "findings": [
    {{"field": "Vision Unaided Distance", "right": "6/6", "left": "6/9"}}
  ],
  "confirmation": "<a short, warm, natural Hindi-English (Hinglish) sentence confirming what you noted, e.g. 'Maine note kar liya — Right eye ka vision 6/6 aur Left eye ka 6/9.' Keep it under 25 words, sound like a helpful assistant, not a robot.>"
}}
If nothing clinically meaningful was said, return {{"findings": [], "confirmation": "<a brief, friendly Hinglish line asking the doctor to repeat or clarify>"}}.
"""


async def parse_exam_note(transcript: str, patient_context: str = "") -> Dict:
    """Turns one spoken sentence/utterance from the doctor into structured
    right/left-eye findings plus a friendly confirmation line to speak back."""
    fallback = {
        "findings": [],
        "confirmation": "Maine sun liya, lekin abhi note nahi kar paya — please dobara try karein ya manually enter karein.",
    }
    if not GROQ_API_KEY or GROQ_API_KEY.strip() in ("", "your_groq_api_key_here"):
        return fallback

    user_msg = transcript if not patient_context else f"[Context: {patient_context}]\n{transcript}"
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        "temperature": 0.2,
        "max_completion_tokens": 700,
        "response_format": {"type": "json_object"},
        # gpt-oss models default to 'medium' reasoning and can spend most of
        # the token budget "thinking" before ever emitting JSON — 'low' keeps
        # this fast for a simple extraction task and leaves room for output.
        "reasoning_effort": "low",
    }
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(GROQ_URL, json=payload, headers=headers)
            if r.status_code != 200:
                print(f"❌ Exam parse failed [{r.status_code}]: {r.text}")
                return fallback
            raw = r.json()["choices"][0]["message"]["content"].strip()
            if raw.startswith("```"):
                raw = raw.strip("`")
                if raw.lower().startswith("json"):
                    raw = raw[4:]
                raw = raw.strip()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                print(f"❌ Exam parse: model returned non-JSON: {raw!r}")
                return fallback
            data.setdefault("findings", [])
            data.setdefault("confirmation", "Note kar liya.")
            return data
    except Exception as e:
        print(f"❌ Exam parse error: {e}")
        return fallback
