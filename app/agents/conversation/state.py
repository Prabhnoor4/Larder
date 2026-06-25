"""Shared state for the conversation agent graph."""

from typing import Any, Optional, TypedDict


class ConversationState(TypedDict):
    """State passed between nodes of the conversation agent."""

    # Input: the user's latest message.
    user_message: str

    # The conversation this turn belongs to (None for a brand-new conversation).
    conversation_id: Optional[int]

    # Prior messages in the conversation, as {"role", "content"} dicts.
    history: list[dict[str, Any]]

    # Achievements retrieved as grounding context, as plain dicts.
    retrieved_context: list[dict[str, Any]]

    # The tool calls the agent planned, each annotated with its result.
    tool_calls_made: list[dict[str, Any]]

    # The final assistant response.
    response: str

    # An error message if something went wrong during the turn.
    error: Optional[str]
