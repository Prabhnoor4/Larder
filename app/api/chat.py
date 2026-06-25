"""Chat API: streaming conversation turns plus conversation management."""

import json
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agents.conversation.graph import stream_conversation_turn
from app.db import get_db
from app.models import Conversation, Message
from app.schemas.chat import (
    ChatRequest,
    ConversationList,
    ConversationRead,
    MessageRead,
)

# user_id is hardcoded for now; multi-user support comes later.
DEFAULT_USER_ID = 1

# Keep auto-generated conversation titles short.
TITLE_MAX_LENGTH = 60

router = APIRouter(tags=["chat"])


def _sse_event(payload: dict[str, Any]) -> str:
    """Format a payload as a Server-Sent Events 'data:' frame."""
    return f"data: {json.dumps(payload)}\n\n"


def _title_from_message(message: str) -> str:
    """Build a short conversation title from the first user message."""
    title = message.strip().splitlines()[0] if message.strip() else "New conversation"
    if len(title) > TITLE_MAX_LENGTH:
        title = title[:TITLE_MAX_LENGTH] + "…"
    return title


def _to_message_read(message: Message) -> MessageRead:
    """Convert a Message row into its API shape."""
    return MessageRead(
        id=message.id,
        role=message.role,
        content=message.content,
        tool_calls=message.tool_calls,
        created_at=message.created_at,
    )


@router.post("/chat")
async def chat(
    request: ChatRequest, db: AsyncSession = Depends(get_db)
) -> StreamingResponse:
    """Stream an assistant response, creating the conversation if needed."""
    conversation_id = request.conversation_id
    if conversation_id is None:
        conversation = Conversation(
            user_id=DEFAULT_USER_ID, title=_title_from_message(request.message)
        )
        db.add(conversation)
        await db.flush()  # assign the new conversation id
        conversation_id = conversation.id

    async def event_stream() -> AsyncIterator[str]:
        # Tell the client which conversation this is (useful for new ones).
        yield _sse_event({"type": "start", "conversation_id": conversation_id})
        async for event in stream_conversation_turn(db, conversation_id, request.message):
            yield _sse_event(event)
        yield _sse_event({"type": "done"})

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/conversations", response_model=ConversationList)
async def list_conversations(db: AsyncSession = Depends(get_db)) -> ConversationList:
    """List the user's active (not soft-deleted) conversations, newest first."""
    filters = [
        Conversation.user_id == DEFAULT_USER_ID,
        Conversation.deleted_at.is_(None),
    ]
    total = await db.scalar(
        select(func.count()).select_from(Conversation).where(*filters)
    )
    result = await db.execute(
        select(Conversation).where(*filters).order_by(Conversation.updated_at.desc())
    )
    conversations = result.scalars().all()

    # List view omits the messages to keep the response light.
    items = [
        ConversationRead(
            id=conversation.id,
            title=conversation.title,
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
        )
        for conversation in conversations
    ]
    return ConversationList(items=items, total=total or 0)


@router.get("/conversations/{conversation_id}", response_model=ConversationRead)
async def get_conversation(
    conversation_id: int, db: AsyncSession = Depends(get_db)
) -> ConversationRead:
    """Return a single conversation with all of its messages."""
    query = (
        select(Conversation)
        .where(
            Conversation.id == conversation_id,
            Conversation.user_id == DEFAULT_USER_ID,
            Conversation.deleted_at.is_(None),
        )
        .options(selectinload(Conversation.messages))
    )
    conversation = (await db.execute(query)).scalar_one_or_none()
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    return ConversationRead(
        id=conversation.id,
        title=conversation.title,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
        messages=[_to_message_read(message) for message in conversation.messages],
    )


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: int, db: AsyncSession = Depends(get_db)
) -> None:
    """Soft-delete a conversation by stamping deleted_at."""
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None or conversation.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    conversation.deleted_at = datetime.now(timezone.utc)
    await db.flush()
