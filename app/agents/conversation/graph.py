"""The conversation agent as a compiled LangGraph, plus its entry point.

Graph flow:

    START -> route -> (retrieve if a search was planned) -> tool_executor
          -> synthesize -> END
"""

from collections.abc import AsyncIterator
from typing import Any

from langgraph.graph import END, START, StateGraph
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.conversation.nodes import (
    SEARCH_TOOL,
    retrieve_node,
    route_node,
    synthesize_node,
    tool_executor_node,
)
from app.agents.conversation.state import ConversationState
from app.models import Message


def route_after_planning(state: ConversationState) -> str:
    """Go to retrieval only if the plan includes a search, else skip to tools."""
    has_search = any(call["tool"] == SEARCH_TOOL for call in state["tool_calls_made"])
    return "retrieve" if has_search else "tool_executor"


def _build_graph() -> Any:
    """Build and compile the conversation StateGraph."""
    builder = StateGraph(ConversationState)

    builder.add_node("route", route_node)
    builder.add_node("retrieve", retrieve_node)
    builder.add_node("tool_executor", tool_executor_node)
    builder.add_node("synthesize", synthesize_node)

    builder.add_edge(START, "route")
    builder.add_conditional_edges(
        "route",
        route_after_planning,
        {"retrieve": "retrieve", "tool_executor": "tool_executor"},
    )
    builder.add_edge("retrieve", "tool_executor")
    builder.add_edge("tool_executor", "synthesize")
    builder.add_edge("synthesize", END)

    return builder.compile()


# The compiled graph, ready to invoke.
conversation_graph = _build_graph()


async def _load_history(db: AsyncSession, conversation_id: int) -> list[dict[str, Any]]:
    """Load prior messages for a conversation as {"role", "content"} dicts."""
    query = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.id)
    )
    messages = (await db.execute(query)).scalars().all()
    return [{"role": message.role, "content": message.content} for message in messages]


def _build_initial_state(
    user_message: str, conversation_id: int, history: list[dict[str, Any]]
) -> ConversationState:
    """Build the starting ConversationState for one turn."""
    return {
        "user_message": user_message,
        "conversation_id": conversation_id,
        "history": history,
        "retrieved_context": [],
        "tool_calls_made": [],
        "response": "",
        "error": None,
    }


async def run_conversation_turn(
    db: AsyncSession, conversation_id: int, user_message: str
) -> str:
    """Run the conversation graph for one turn and persist both messages.

    Args:
        db: Database session (used to load history and persist messages).
        conversation_id: The conversation this turn belongs to.
        user_message: The user's message.

    Returns:
        The assistant's response text.
    """
    history = await _load_history(db, conversation_id)
    initial_state = _build_initial_state(user_message, conversation_id, history)

    final_state = await conversation_graph.ainvoke(initial_state)
    response_text = final_state.get("response") or ""

    await _persist_turn(db, conversation_id, user_message, response_text, final_state)
    return response_text


async def _persist_turn(
    db: AsyncSession,
    conversation_id: int,
    user_message: str,
    response_text: str,
    final_state: dict[str, Any],
) -> None:
    """Save the user message and the assistant reply (with tool calls made)."""
    db.add(Message(conversation_id=conversation_id, role="user", content=user_message))
    db.add(
        Message(
            conversation_id=conversation_id,
            role="assistant",
            content=response_text,
            tool_calls={"calls": final_state.get("tool_calls_made", [])},
        )
    )
    await db.flush()


async def stream_conversation_turn(
    db: AsyncSession, conversation_id: int, user_message: str
) -> AsyncIterator[dict[str, Any]]:
    """Run one turn, yielding typed events as the answer is generated.

    Yields event dicts:
      - {"type": "context", "achievements": [{"id", "title"}, ...]} once, when
        grounding context has been retrieved.
      - {"type": "token", "content": "..."} for each token of the response.
    Both messages are persisted once the turn completes.

    Args:
        db: Database session (used to load history and persist messages).
        conversation_id: The conversation this turn belongs to.
        user_message: The user's message.

    Yields:
        Event dicts describing the turn as it streams.
    """
    history = await _load_history(db, conversation_id)
    initial_state = _build_initial_state(user_message, conversation_id, history)

    final_state: dict[str, Any] = {}
    collected_tokens = []
    context_sent = False
    # "custom" carries the streamed tokens; "values" carries state snapshots so
    # we can surface the retrieved context and keep the final state to persist.
    async for mode, data in conversation_graph.astream(
        initial_state, stream_mode=["custom", "values"]
    ):
        if mode == "custom":
            collected_tokens.append(data)
            yield {"type": "token", "content": data}
        elif mode == "values":
            final_state = data
            # Surface the grounding achievements once, so the UI can cite them.
            if not context_sent and data.get("retrieved_context"):
                context_sent = True
                citations = [
                    {"id": item["id"], "title": item["title"]}
                    for item in data["retrieved_context"]
                ]
                yield {"type": "context", "achievements": citations}

    response_text = final_state.get("response") or "".join(collected_tokens)
    await _persist_turn(db, conversation_id, user_message, response_text, final_state)
