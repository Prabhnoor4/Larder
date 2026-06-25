from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel


class ChatRequest(BaseModel):
    """A single chat turn from the user."""

    message: str
    conversation_id: Optional[int] = None


class MessageRead(BaseModel):
    """A single message in a conversation."""

    id: int
    role: str
    content: str
    tool_calls: Optional[dict[str, Any]]
    created_at: datetime


class ConversationRead(BaseModel):
    """A conversation, optionally with its messages.

    `messages` is populated on the detail endpoint and empty in list views.
    """

    id: int
    title: Optional[str]
    created_at: datetime
    updated_at: datetime
    messages: list[MessageRead] = []


class ConversationList(BaseModel):
    """A list of conversations plus the total count."""

    items: list[ConversationRead]
    total: int
