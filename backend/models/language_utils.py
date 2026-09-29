from __future__ import annotations
import re

def validate_child_age(age: int) -> tuple:
    if age < 0:   return False, "Age cannot be negative."
    if age > 120: return False, "Please enter a valid age."
    return True, ""

def detect_language(text: str) -> str:
    t = text.lower()
    if any(s in t for s in ["hindi", "hindi mein", "english nahi"]):
        return "hi"
    if any(s in t for s in ["hinglish", "mix", "dono"]):
        return "hinglish"
    return "en"

# ── Shared tokenizer ─────────────────────────────────────────────────────────
# IMPORTANT: this deliberately does NOT use \w-based regex tokenizing.
# Python's \w excludes Unicode "combining mark" characters (category Mn/Mc) —
# and Devanagari vowel signs/nasalization marks (ा ँ ी ं etc.) are exactly
# that. A \w-based split silently breaks Hindi words apart at every vowel
# sign ("हाँ" -> just "ह"), causing Yes/No and ending-phrase detection to fail
# on any Hindi text. Instead we strip ONLY actual punctuation characters and
# split on whitespace, leaving every language's letters completely untouched.
_PUNCT_RE = re.compile(r"[।,.!?;:\"'`()\[\]{}]+")

def tokenize(text: str) -> set:
    t = _PUNCT_RE.sub(" ", (text or "").strip().lower())
    return set(t.split())

# ── Answer validation for the deterministic module flows ──────────────────
# Small, dependency-free parsers so questions (Yes/No, choices, free text)
# are validated server-side instead of trusting the LLM to enforce them.

_YES_WORDS = {"yes","y","yeah","yep","sure","ok","okay","haan","ha","han",
              "हाँ","हां","theek","thik hai","theek hai"}
_NO_WORDS  = {"no","n","nope","nahi","nahin","नहीं","na"}

def parse_yes_no(text: str):
    """Returns (is_valid, bool_value_or_None)."""
    t = (text or "").strip().lower()
    tokens = tokenize(text)
    if t in _YES_WORDS or tokens & _YES_WORDS:
        return True, True
    if t in _NO_WORDS or tokens & _NO_WORDS:
        return True, False
    return False, None

def parse_choice(text: str, options: dict):
    """options: {normalized_value: [keyword,...]}. Returns (is_valid, normalized_value_or_None)."""
    t = (text or "").strip().lower()
    for value, keywords in options.items():
        if any(kw in t for kw in keywords):
            return True, value
    return False, None

def validate_free_text(text: str, min_len: int = 1):
    """Returns (is_valid, error_message_or_None). Rejects empty/whitespace-only answers."""
    if text is None or len(text.strip()) < min_len:
        return False, "Please share a brief answer so I can record it correctly."
    return True, None

def validate_name(text: str, field_label: str = "Name"):
    """Returns (is_valid, error_message_or_None). Requires at least 2 actual
    letters (Latin or Devanagari) — rejects empty, single-character, or
    purely numeric/symbol input like '1' or '...'."""
    t = (text or "").strip()
    letters_only = re.sub(r"[^a-zA-Z\u0900-\u097F]", "", t)
    if len(letters_only) < 2:
        return False, f"{field_label} should be at least 2 letters."
    return True, None

def validate_indian_mobile(text: str):
    """Returns (is_valid, error_message_or_None, clean_10_digit_number_or_None).
    Requires exactly 10 digits starting with 6-9 (valid Indian mobile prefix
    range) — strips a leading +91/91/0 if present, then enforces the rest."""
    digits = re.sub(r"\D", "", text or "")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10:
        return False, "Please enter a valid 10-digit mobile number.", None
    if digits[0] not in "6789":
        return False, "That doesn't look like a valid Indian mobile number — it should start with 6, 7, 8, or 9.", None
    return True, None, digits


def validate_aadhaar(text: str):
    """Returns (is_valid, error_message_or_None, clean_12_digit_number_or_None).
    Aadhaar collection is optional in the registration flow — this only
    validates the *format* (12 digits, doesn't start with 0 or 1 per UIDAI's
    numbering rule); it does not verify the number is real or belongs to
    the patient. Full numbers are stored as given — doctor-side displays
    should mask all but the last 4 digits (see clinical-dashboard.js)."""
    digits = re.sub(r"\D", "", text or "")
    if len(digits) != 12:
        return False, "Aadhaar number should be exactly 12 digits.", None
    if digits[0] in "01":
        return False, "That doesn't look like a valid Aadhaar number.", None
    return True, None, digits
