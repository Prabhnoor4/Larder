"""LangGraph nodes for the conversation agent.

The agent plans which tools to call (route), pulls grounding context
(retrieve), runs the planned tools (tool_executor), and writes the final
answer (synthesize). Nodes that touch the database open their own session.
Nodes record problems in `state["error"]` instead of crashing the graph.
"""

from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from langgraph.config import get_stream_writer
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.conversation.state import ConversationState
from app.agents.shared.llm_node import call_llm_with_schema
from app.agents.shared.prompts import load_prompt
from app.db import AsyncSessionLocal
from app.models import Achievement
from app.services.llm import complete
from app.tools.achievements import search_achievements_hybrid
from app.tools.aggregation import aggregate_skills, identify_gaps
from app.tools.drafting import (
    draft_resume_bullets,
    draft_review_narrative,
    find_star_examples,
)

# user_id is hardcoded for now; multi-user support comes later.
DEFAULT_USER_ID = 1

# Tool name used to pull grounding context (handled by retrieve_node).
SEARCH_TOOL = "search_achievements"

# How many achievements to retrieve for context.
CONTEXT_LIMIT = 8

CONVERSATION_SYSTEM_PROMPT = load_prompt("conversation_system.md")

ROUTE_SYSTEM_PROMPT = """\
You plan how to answer a user's message about their career data by choosing
which tools to call. Return a list of tool calls (it may be empty for small
talk).

Available tools:
- search_achievements(query): retrieve relevant achievements for context. Use
  this whenever answering needs the user's actual work. Put it first.
- aggregate_skills(): summarize the user's skills by frequency and recency.
- identify_gaps(target_role): compare skills to a target role and suggest focus.
- draft_resume_bullets(tone, count): write resume bullets from retrieved
  achievements. Pair it with search_achievements so there are achievements to use.
- draft_review_narrative(start_date, end_date): write a performance review for a
  date range.
- find_star_examples(theme, count): find STAR-method stories for a theme.

Only include the fields each tool needs. If the user is just chatting and needs
no data, return an empty list of tool calls.
"""


class PlannedCall(BaseModel):
    """One tool the agent intends to call, with any arguments it needs."""

    tool: str
    query: Optional[str] = None
    target_role: Optional[str] = None
    theme: Optional[str] = None
    achievement_ids: Optional[list[int]] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    tone: str = "professional"
    count: int = 5


class RoutingDecision(BaseModel):
    """The set of tool calls the agent plans to make for this turn."""

    tool_calls: list[PlannedCall]


def _achievement_to_dict(achievement: Achievement) -> dict[str, Any]:
    """Serialize an achievement into the plain dict the agent passes around."""
    return {
        "id": achievement.id,
        "title": achievement.title,
        "narrative": achievement.narrative,
        "category": achievement.category,
        "skills": achievement.skills,
        "impact_summary": achievement.impact_summary,
    }


async def route_node(state: ConversationState) -> ConversationState:
    """Decide which tools to call for this message."""
    try:
        prompt = f"User message:\n{state['user_message']}"
        decision = await call_llm_with_schema(
            prompt=prompt,
            system=ROUTE_SYSTEM_PROMPT,
            output_schema=RoutingDecision,
        )
        # Store the plan; results get attached as each call runs.
        state["tool_calls_made"] = [call.model_dump(mode="json") for call in decision.tool_calls]
    except Exception as error:
        state["error"] = f"route_node failed: {error}"
        state["tool_calls_made"] = []
    return state


async def retrieve_node(state: ConversationState) -> ConversationState:
    """Run any planned search to populate grounding context."""
    try:
        # Find the first planned search call and use its query (fall back to the
        # raw user message if the planner didn't give one).
        search_calls = [
            call for call in state["tool_calls_made"] if call["tool"] == SEARCH_TOOL
        ]
        if not search_calls:
            return state

        query = search_calls[0].get("query") or state["user_message"]
        async with AsyncSessionLocal() as db:
            achievements = await search_achievements_hybrid(
                db, query=query, user_id=DEFAULT_USER_ID, limit=CONTEXT_LIMIT
            )

        context = [_achievement_to_dict(item) for item in achievements]
        state["retrieved_context"] = context
        # Record what the search returned on the planned call.
        for call in search_calls:
            call["result"] = f"{len(context)} achievements retrieved"
    except Exception as error:
        state["error"] = f"retrieve_node failed: {error}"
    return state


async def _execute_tool(
    db: AsyncSession, call: dict[str, Any], retrieved_context: list[dict[str, Any]]
) -> Any:
    """Run a single planned (non-search) tool call and return its result."""
    tool = call["tool"]

    if tool == "aggregate_skills":
        return await aggregate_skills(db, user_id=DEFAULT_USER_ID)

    if tool == "identify_gaps":
        return await identify_gaps(
            db, user_id=DEFAULT_USER_ID, target_role=call.get("target_role")
        )

    if tool == "draft_resume_bullets":
        # Use explicitly chosen ids, or fall back to whatever we retrieved.
        achievement_ids = call.get("achievement_ids") or [
            item["id"] for item in retrieved_context
        ]
        return await draft_resume_bullets(
            db,
            achievement_ids=achievement_ids,
            user_id=DEFAULT_USER_ID,
            tone=call.get("tone", "professional"),
            count=call.get("count", 5),
        )

    if tool == "draft_review_narrative":
        # Default to the last 12 months if the planner didn't give a range.
        end_date = call.get("end_date") or datetime.now(timezone.utc)
        start_date = call.get("start_date") or (end_date - timedelta(days=365))
        return await draft_review_narrative(
            db,
            start_date=start_date,
            end_date=end_date,
            user_id=DEFAULT_USER_ID,
        )

    if tool == "find_star_examples":
        theme = call.get("theme") or call.get("query") or "general"
        return await find_star_examples(
            db, theme=theme, user_id=DEFAULT_USER_ID, count=call.get("count", 3)
        )

    return f"Unknown tool: {tool}"


async def tool_executor_node(state: ConversationState) -> ConversationState:
    """Execute every planned tool call except the search (done in retrieve)."""
    try:
        async with AsyncSessionLocal() as db:
            for call in state["tool_calls_made"]:
                if call["tool"] == SEARCH_TOOL:
                    continue
                try:
                    call["result"] = await _execute_tool(
                        db, call, state["retrieved_context"]
                    )
                except Exception as tool_error:
                    # One failing tool shouldn't sink the whole turn.
                    call["result"] = f"error: {tool_error}"
    except Exception as error:
        state["error"] = f"tool_executor_node failed: {error}"
    return state


def _build_context_block(state: ConversationState) -> str:
    """Render retrieved achievements and tool results for the system prompt."""
    sections = []

    if state["retrieved_context"]:
        lines = [
            f"- {item['title']}: {item['narrative']}"
            for item in state["retrieved_context"]
        ]
        sections.append("# Retrieved achievements\n" + "\n".join(lines))

    tool_results = [
        f"- {call['tool']}: {call.get('result')}"
        for call in state["tool_calls_made"]
        if call["tool"] != SEARCH_TOOL and "result" in call
    ]
    if tool_results:
        sections.append("# Tool results\n" + "\n".join(tool_results))

    return "\n\n".join(sections)


async def synthesize_node(state: ConversationState) -> ConversationState:
    """Write the final response, streaming tokens out as they arrive.

    Tokens are pushed through LangGraph's stream writer so a streaming caller
    (the chat endpoint) can forward them over SSE. The full text is also
    accumulated into the state for non-streaming callers — when the graph is
    invoked without a custom stream, the writer is simply a no-op.
    """
    try:
        context_block = _build_context_block(state)
        system_prompt = CONVERSATION_SYSTEM_PROMPT
        if context_block:
            system_prompt = f"{CONVERSATION_SYSTEM_PROMPT}\n\n{context_block}"

        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(state["history"])
        messages.append({"role": "user", "content": state["user_message"]})

        # get_stream_writer() returns a no-op when the graph isn't streaming.
        emit_token = get_stream_writer()

        collected_tokens = []
        stream = await complete(messages=messages, stream=True)
        async for chunk in stream:
            token = chunk.choices[0].delta.content
            if token:
                collected_tokens.append(token)
                emit_token(token)

        state["response"] = "".join(collected_tokens)
    except Exception as error:
        state["error"] = f"synthesize_node failed: {error}"
        state["response"] = (
            "Sorry — I hit an error putting that answer together. Please try again."
        )
    return state
