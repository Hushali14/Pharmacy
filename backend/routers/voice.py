import edge_tts
import httpx
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from config import GROQ_API_KEY

router = APIRouter()

# Microsoft Edge's free neural TTS voices — no API key or account needed.
# en-IN / hi-IN give natural Indian-accented English and Hindi speech.
VOICE_MAP = {
    "en":       "en-IN-NeerjaNeural",   # Indian English, female
    "hi":       "hi-IN-SwaraNeural",    # Hindi, female
    "hinglish": "hi-IN-SwaraNeural",
}

# Default voice was noticeably slow — speed it up a bit.
SPEECH_RATE = "+20%"


class TTSRequest(BaseModel):
    text: str
    lang: str | None = "en"


@router.post("/tts", tags=["Voice"])
async def text_to_speech(req: TTSRequest):
    if not req.text or not req.text.strip():
        raise HTTPException(400, "text is required")

    voice = VOICE_MAP.get(req.lang or "en", VOICE_MAP["en"])

    async def audio_generator():
        try:
            communicate = edge_tts.Communicate(req.text, voice, rate=SPEECH_RATE)
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    yield chunk["data"]
        except Exception as e:
            print(f"❌ Edge TTS failed: {e}")
            # Can't raise HTTPException mid-stream; just end the stream.
            return

    # Streaming lets the browser start receiving/playing bytes as soon as
    # they're generated instead of waiting for the entire clip to finish
    # rendering on the backend first — cuts down the perceived delay.
    return StreamingResponse(audio_generator(), media_type="audio/mpeg")


# ── Speech-to-text: Groq Whisper (server-side, replaces/backs up the ─────────
# browser's Web Speech API) ───────────────────────────────────────────────────
# Web Speech API (used by frontend/static/js/voice.js's listen()) is free
# and needs no server round-trip, but it's Chrome/Edge-only and noticeably
# weaker on Hindi/Hinglish. Groq's hosted Whisper is fast (Groq's inference
# hardware), free-tier friendly, works in any browser that can record audio
# (MediaRecorder), and is meaningfully more accurate on Hindi/Hinglish
# speech. Frontend should prefer this and fall back to Web Speech API only
# if this call fails (e.g. GROQ_API_KEY not configured).
GROQ_TRANSCRIBE_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
WHISPER_MODEL = "whisper-large-v3-turbo"  # Groq's fastest Whisper variant


@router.post("/voice/transcribe", tags=["Voice"])
async def transcribe(file: UploadFile = File(...), lang: str = Form("en")):
    if not GROQ_API_KEY or GROQ_API_KEY.strip() in ("", "your_groq_api_key_here"):
        raise HTTPException(503, "Server-side transcription isn't configured — "
                                  "falling back to browser speech recognition.")

    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(400, "No audio received.")

    # Whisper wants an ISO-639-1 code; "hinglish" isn't one — Hindi audio
    # with English code-switching still transcribes best when told "hi".
    whisper_lang = {"en": "en", "hi": "hi", "hinglish": "hi"}.get(lang, "en")

    files = {"file": (file.filename or "audio.webm", audio_bytes, file.content_type or "audio/webm")}
    data = {"model": WHISPER_MODEL, "language": whisper_lang, "response_format": "json"}
    headers = {"Authorization": f"Bearer {GROQ_API_KEY}"}

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(GROQ_TRANSCRIBE_URL, files=files, data=data, headers=headers)
            resp.raise_for_status()
            result = resp.json()
    except Exception as e:
        print(f"❌ Groq Whisper transcription failed: {e}")
        raise HTTPException(502, "Transcription service unavailable — please try again or type your answer.")

    return {"transcript": result.get("text", "").strip()}
