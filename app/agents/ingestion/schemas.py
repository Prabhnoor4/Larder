"""Structured-output schemas for the ingestion agent's LLM calls.

These Pydantic models define the exact shape we ask the LLM to return at each
step, via the `call_llm_with_schema` helper.
"""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class AchievementDraft(BaseModel):
    """A drafted achievement produced by the extractor (and refined later)."""

    title: str
    narrative: str
    category: str
    skills: list[str] = []
    impact_summary: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    confidence: Optional[float] = None


class Critique(BaseModel):
    """The critic's verdict on a draft achievement."""

    passed: bool
    issues: list[str] = []
    suggestions: list[str] = []
