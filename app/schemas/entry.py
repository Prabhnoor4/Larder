from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class EntryCreate(BaseModel):
    """What the client sends when creating a journal entry."""

    content: str = Field(min_length=1)
    tags: list[str] = []
    source: Literal["journal"] = "journal"
    metadata: dict[str, Any] = {}


class EntryRead(BaseModel):
    """A single entry as returned by the API."""

    id: int
    content: str
    tags: list[str]
    source: str
    metadata: dict[str, Any]
    processed_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime


class EntryList(BaseModel):
    """A page of entries plus the total count for pagination."""

    items: list[EntryRead]
    total: int
