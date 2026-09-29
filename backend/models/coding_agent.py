from __future__ import annotations
"""
A16 — Clinical Coding Agent (CareFlow MVP registry) — NEW

"Auto-suggests ICD-10-AM, MBS item numbers, SNOMED codes from clinical
notes. Human approval required before billing." (CareFlow spec, Phase 2)

Deterministic keyword-match against a small curated ophthalmology code
table (safer + fully auditable for a single-clinic MVP than an LLM
guessing billing codes). Every suggestion is saved unapproved and MUST be
confirmed by the doctor/biller before it is used for any billing/claims
purpose — this agent never submits a code anywhere itself.
"""
from typing import Dict, List
from models.database import save_coding_suggestion, get_coding_suggestions, approve_coding_suggestion

# A small curated table — extend freely; this is meant to be reviewed and
# grown by clinical/billing staff, not auto-learned.
CODE_TABLE = [
    {"keywords": ["esotropia"], "icd10": "H50.00", "snomed": "16537009", "label": "Esotropia, unspecified"},
    {"keywords": ["exotropia"], "icd10": "H50.10", "snomed": "38449006", "label": "Exotropia, unspecified"},
    {"keywords": ["amblyopia", "lazy eye"], "icd10": "H53.00", "snomed": "22086003", "label": "Amblyopia, unspecified"},
    {"keywords": ["nystagmus"], "icd10": "H55.00", "snomed": "17590005", "label": "Nystagmus, unspecified"},
    {"keywords": ["papilledema", "papilloedema"], "icd10": "H47.10", "snomed": "18068001", "label": "Papilledema, unspecified"},
    {"keywords": ["ptosis"], "icd10": "H02.409", "snomed": "16021007", "label": "Unspecified ptosis of eyelid"},
    {"keywords": ["glaucoma", "elevated iop", "elevated intraocular pressure"],
     "icd10": "H40.9", "snomed": "23986001", "label": "Glaucoma, unspecified"},
    {"keywords": ["convergence insufficiency"], "icd10": "H51.11", "snomed": "246718001",
     "label": "Convergence insufficiency"},
    {"keywords": ["refractive error", "myopia"], "icd10": "H52.10", "snomed": "57190000", "label": "Myopia, unspecified"},
    {"keywords": ["hyperopia"], "icd10": "H52.00", "snomed": "18024008", "label": "Hyperopia, unspecified"},
]


def suggest_codes(patient_id: int, diagnosis_text: str) -> Dict:
    text = (diagnosis_text or "").lower()
    matches = [row for row in CODE_TABLE if any(k in text for k in row["keywords"])]
    saved: List[Dict] = []
    for m in matches:
        sid = save_coding_suggestion(patient_id, diagnosis_text, m["icd10"], m["snomed"])
        saved.append({"suggestion_id": sid, **m})
    return {
        "patient_id": patient_id,
        "diagnosis_text": diagnosis_text,
        "suggestions": saved,
        "note": "Suggestions require doctor/biller approval before use in any claim.",
    }


def list_suggestions(patient_id: int):
    return get_coding_suggestions(patient_id)


def approve_suggestion(suggestion_id: int):
    approve_coding_suggestion(suggestion_id)
    return {"suggestion_id": suggestion_id, "status": "approved"}
