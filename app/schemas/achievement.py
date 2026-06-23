from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel


class EvidenceRead(BaseModel):
    """A raw entry that supports an achievement, plus its evidence role."""

    evidence_link_id: int
    role: str
    raw_entry_id: int
    content: str
    source: str
    created_at: datetime


class AchievementRead(BaseModel):
    """An achievement as returned by the API.

    `evidence` is populated on the detail endpoint and left empty in list views.
    """

    id: int
    user_id: int
    title: str
    narrative: str
    category: str
    skills: list[str]
    impact_summary: Optional[str]
    started_at: Optional[datetime]
    completed_at: Optional[datetime]
    status: str
    confidence: Optional[float]
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    evidence: list[EvidenceRead] = []


class AchievementUpdate(BaseModel):
    """Editable fields on an achievement (all optional)."""

    title: Optional[str] = None
    narrative: Optional[str] = None
    skills: Optional[list[str]] = None
    category: Optional[str] = None
    impact_summary: Optional[str] = None
    status: Optional[str] = None


class AchievementList(BaseModel):
    """A page of achievements plus the total count for pagination."""

    items: list[AchievementRead]
    total: int
