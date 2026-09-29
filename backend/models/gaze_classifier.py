from __future__ import annotations
import base64
import json
import httpx
from config import GROQ_API_KEY

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
# Current Groq multimodal (vision + JSON mode) model. If this is ever
# retired, swap for whatever Groq's current vision model is at the time —
# check console.groq.com/docs/vision.
VISION_MODEL = "qwen/qwen3.6-27b"

VALID_POSITIONS = [
    "up_left", "up", "up_right",
    "left", "primary", "right",
    "down_left", "down", "down_right",
]

SYSTEM_PROMPT = """You are assisting an ophthalmologist with a "9-gaze" ocular motility exam photo set.
In this exam, a patient is photographed looking in 9 directions to check eye alignment and movement —
arranged conceptually as a 3x3 grid:

  up_left     up        up_right
  left        primary   right
  down_left   down      down_right

"primary" means looking straight ahead at the camera. The other 8 are named for the direction the
patient's eyes (not the doctor's view) are pointed — e.g. "right" means the patient is looking to
their own right, "up_left" means looking up and to their own left.

Given ONE photo from this set, determine which of these 9 directions the patient's eyes are looking
in, based on the position of the iris/pupil within the visible eye (palpebral fissure) of both eyes.

Respond ONLY with valid JSON in this exact shape, no markdown, no commentary:
{"position": "<one of the 9 keys above>", "confidence": "<low|medium|high>"}
"""


async def classify_gaze_photo(image_bytes: bytes, mime_type: str = "image/jpeg") -> dict:
    """Returns {"position": ..., "confidence": ...}.

    ⚡ FUTURE ML MODEL HOOK POINT ⚡
    This function is the single place that decides gaze direction from a
    photo. Right now it calls Groq's hosted vision model. Once a custom
    ML model is trained (e.g. a CNN classifying iris/pupil position), swap
    the body of this function to call that model instead — nothing else
    in the app needs to change, since every caller only depends on this
    function's {"position", "confidence"} return shape.

    Falls back to a low-confidence 'primary' guess if the API key is
    missing or the call fails, so the frontend always has *something* to
    place — the doctor can always manually correct the slot afterwards."""
    fallback = {"position": "primary", "confidence": "low"}
    if not GROQ_API_KEY or GROQ_API_KEY.strip() in ("", "your_groq_api_key_here"):
        return fallback

    b64 = base64.b64encode(image_bytes).decode()
    data_url = f"data:{mime_type};base64,{b64}"

    payload = {
        "model": VISION_MODEL,
        "messages": [
            {"role": "user", "content": [
                {"type": "text", "text": SYSTEM_PROMPT + "\n\nWhich of the 9 gaze positions is this photo?"},
                {"type": "image_url", "image_url": {"url": data_url}},
            ]},
        ],
        "temperature": 0.1,
        "max_completion_tokens": 500,
        "response_format": {"type": "json_object"},
        # qwen3.6-27b defaults to "thinking mode" and can burn the whole
        # token budget on reasoning before ever emitting the JSON answer,
        # which is what was causing "Failed to validate JSON" (empty
        # failed_generation) below. Force non-thinking mode for this
        # simple classification task.
        "reasoning_effort": "none",
    }
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}", "Content-Type": "application/json"}

    try:
        async with httpx.AsyncClient(timeout=25) as client:
            r = await client.post(GROQ_URL, json=payload, headers=headers)
            if r.status_code != 200:
                print(f"❌ Gaze photo classification failed [{r.status_code}]: {r.text}")
                return fallback
            raw = r.json()["choices"][0]["message"]["content"]
            raw = raw.strip()
            if raw.startswith("```"):
                raw = raw.strip("`")
                if raw.lower().startswith("json"):
                    raw = raw[4:]
                raw = raw.strip()
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                print(f"❌ Gaze photo classification: model returned non-JSON: {raw!r}")
                return fallback
            position = data.get("position", "primary")
            if position not in VALID_POSITIONS:
                position = "primary"
            confidence = data.get("confidence", "medium")
            return {"position": position, "confidence": confidence}
    except Exception as e:
        print(f"❌ Gaze photo classification error: {e}")
        return fallback
