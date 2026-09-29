from __future__ import annotations
"""
A07 — Accessibility Agent (CareFlow MVP registry) — NEW

"AAC symbol mode, cognitive adaptation, carer-proxy interaction, screen
reader optimised responses." (CareFlow spec)

Full AAC (Augmentative and Alternative Communication) symbol-board support
needs a licensed symbol set (e.g. Widgit/PCS) which is a paid asset --
out of scope for this build. What IS built here, and works today with zero
extra services:
  1. A "simplify" pass any other agent's output can be routed through --
     short sentences, common words, one idea per line (helps low-literacy
     guardians, elderly patients, and is a documented first step toward
     AAC/cognitive-adapted content).
  2. A "carer-proxy" flag: marks a session as being conducted by a carer on
     the patient's behalf (so other agents/UI know to address the carer,
     not the patient, and it's logged for consent purposes).
  3. Screen-reader-friendly output: strips emoji/decorative characters and
     expands abbreviations, for text that will be read by a screen reader.
"""
import re
from typing import Dict

_ABBREVIATIONS = {
    "R:": "Right eye:", "L:": "Left eye:", "IOP": "eye pressure",
    "OD": "right eye", "OS": "left eye", "OU": "both eyes",
}

_EMOJI_PATTERN = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF]+", flags=re.UNICODE
)


def simplify_text(text: str, max_sentence_words: int = 12) -> str:
    """Cognitive-adapted rewrite: splits long sentences at natural breaks,
    puts one idea per line. Not an LLM call -- deterministic, so it's safe
    to run on any clinical text without a review gate."""
    if not text:
        return text
    sentences = re.split(r'(?<=[.!?])\s+', text.strip())
    lines = []
    for s in sentences:
        words = s.split()
        if len(words) <= max_sentence_words:
            lines.append(s)
        else:
            # break into chunks at commas first, else fixed word chunks
            parts = re.split(r',\s*', s)
            if len(parts) > 1:
                lines.extend(p.strip().rstrip('.') + '.' for p in parts if p.strip())
            else:
                for i in range(0, len(words), max_sentence_words):
                    lines.append(" ".join(words[i:i + max_sentence_words]))
    return "\n".join(lines)


def for_screen_reader(text: str) -> str:
    """Expands clinical shorthand and strips decorative emoji so a screen
    reader doesn't announce unreadable glyphs or ambiguous abbreviations."""
    if not text:
        return text
    out = _EMOJI_PATTERN.sub("", text)
    for abbr, full in _ABBREVIATIONS.items():
        out = re.sub(rf'\b{re.escape(abbr)}\b', full, out)
    return re.sub(r'\s+', ' ', out).strip()


def adapt_response(text: str, mode: str = "simplify") -> Dict:
    """Single entry point any other agent can call before sending a
    response to a patient/family user. mode: 'simplify' | 'screen_reader' | 'both'."""
    result = text
    if mode in ("simplify", "both"):
        result = simplify_text(result)
    if mode in ("screen_reader", "both"):
        result = for_screen_reader(result)
    return {"original": text, "adapted": result, "mode": mode}


def mark_carer_proxy_session(patient_id: int, carer_name: str, relation: str) -> Dict:
    """Logs that this session is being conducted by a carer on the
    patient's behalf -- written to the same context_audit_log the Context
    Manager (A41) uses, so it's visible in the patient's audit trail."""
    from models.database import log_context_access
    log_context_access(patient_id, "A07", f"carer_proxy_session:{carer_name}:{relation}")
    return {"patient_id": patient_id, "carer_name": carer_name, "relation": relation,
            "note": "Session marked as carer-proxy; agents should address the carer, not assume patient literacy."}
