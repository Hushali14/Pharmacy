from __future__ import annotations
from fastapi import APIRouter
from pydantic import BaseModel
from models import receptionist_agent

router = APIRouter(prefix="/receptionist", tags=["Receptionist Agent (A01)"])


class FAQRequest(BaseModel):
    question: str
    language: str = "en"


@router.post("/ask")
async def ask(data: FAQRequest):
    """Open (no admin password) -- this is the 24/7 public-facing front
    desk, available before/without any patient registration."""
    return await receptionist_agent.answer_faq(data.question, data.language)
