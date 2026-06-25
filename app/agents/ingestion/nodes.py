"""LangGraph nodes for the ingestion agent.

Each node is an async function that takes the IngestionState and returns it with
some fields updated. Nodes that touch the database open their own session, since
LangGraph nodes receive only the state. Every node is wrapped so that a failure
records an error in the state instead of crashing the graph.
"""

import json
from math import sqrt
from typing import Any

from app.agents.ingestion.schemas import AchievementDraft, Critique
from app.agents.shared.llm_node import call_llm_with_schema
from app.agents.shared.prompts import (
    CRITIC_SYSTEM_PROMPT,
    EXTRACTOR_SYSTEM_PROMPT,
    REFINER_SYSTEM_PROMPT,
)
from app.agents.shared.state import IngestionState
from app.db import AsyncSessionLocal
from app.services.embeddings import embedding_service
from app.tools.achievements import create_achievement, find_related_achievements
from app.tools.entries import mark_processed
from app.tools.evidence import link_evidence

# user_id is hardcoded for now; multi-user support comes later.
DEFAULT_USER_ID = 1

# A related achievement above this cosine similarity is treated as a strong match
# (later routed to "update" rather than "create").
STRONG_MATCH_THRESHOLD = 0.85

# Keep the search query bounded so we don't embed an enormous blob of text.
MAX_QUERY_CHARS = 2000


# --- Small helpers ----------------------------------------------------------


def _record_error(state: IngestionState, message: str) -> None:
    """Append an error message to the state without crashing the graph."""
    state.setdefault("errors", []).append(message)


def _get_user_id(state: IngestionState) -> int:
    """Read the user id from the cluster, defaulting to the single-user id."""
    cluster = state.get("cluster") or []
    if cluster:
        return int(cluster[0].get("user_id", DEFAULT_USER_ID))
    return DEFAULT_USER_ID


def _cosine_similarity(first: list[float], second: list[float]) -> float:
    """Return the cosine similarity between two vectors (0.0 if either is empty)."""
    if not first or not second:
        return 0.0
    dot_product = sum(a * b for a, b in zip(first, second))
    first_magnitude = sqrt(sum(a * a for a in first))
    second_magnitude = sqrt(sum(b * b for b in second))
    if first_magnitude == 0 or second_magnitude == 0:
        return 0.0
    return dot_product / (first_magnitude * second_magnitude)


def _build_search_query(cluster: list[dict[str, Any]]) -> str:
    """Build a search query from the combined content of the cluster's entries."""
    combined = "\n".join(entry.get("content", "") for entry in cluster)
    return combined.strip()[:MAX_QUERY_CHARS]


def _format_cluster(cluster: list[dict[str, Any]]) -> str:
    """Render the cluster's entries as readable text for a prompt."""
    sections = []
    for position, entry in enumerate(cluster, start=1):
        tags = ", ".join(entry.get("tags") or [])
        sections.append(
            f"Entry {position} (source: {entry.get('source')}, tags: {tags}):"
        )
        sections.append(entry.get("content", ""))
        sections.append("")
    return "\n".join(sections)


def _format_related(related_achievements: list[dict[str, Any]]) -> str:
    """Render related achievements as readable context for a prompt."""
    if not related_achievements:
        return "None found."
    lines = []
    for achievement in related_achievements:
        lines.append(
            f"- {achievement['title']} "
            f"(category: {achievement['category']}, "
            f"similarity: {achievement['similarity']:.2f})"
        )
        lines.append(f"  {achievement['narrative']}")
    return "\n".join(lines)


def _format_draft(draft: dict[str, Any]) -> str:
    """Render a draft achievement dict as pretty JSON for a prompt."""
    return json.dumps(draft, indent=2, default=str)


def _format_critique_text(critique: Critique) -> str:
    """Turn a Critique object into a single readable string for the state."""
    sections = []
    if critique.issues:
        sections.append("Issues:\n" + "\n".join(f"- {issue}" for issue in critique.issues))
    if critique.suggestions:
        sections.append(
            "Suggestions:\n" + "\n".join(f"- {fix}" for fix in critique.suggestions)
        )
    if not sections:
        return "No issues found."
    return "\n\n".join(sections)


# --- Nodes ------------------------------------------------------------------


async def find_related_node(state: IngestionState) -> IngestionState:
    """Find existing achievements similar to this cluster.

    Populates `related_achievements` with the matches and marks any that are
    strong enough to update instead of creating a new achievement.
    """
    try:
        cluster = state.get("cluster") or []
        user_id = _get_user_id(state)
        query_text = _build_search_query(cluster)

        async with AsyncSessionLocal() as db:
            matches = await find_related_achievements(
                db, query_text=query_text, user_id=user_id, limit=5
            )
            # Embed the query once so we can score similarity for each match.
            query_vector = await embedding_service.embed_one(query_text)

            related_achievements = []
            for achievement in matches:
                similarity = _cosine_similarity(
                    query_vector, achievement.embedding or []
                )
                related_achievements.append(
                    {
                        "id": achievement.id,
                        "title": achievement.title,
                        "narrative": achievement.narrative,
                        "category": achievement.category,
                        "similarity": similarity,
                        # The router reads this to decide update vs. create.
                        "is_strong_match": similarity > STRONG_MATCH_THRESHOLD,
                    }
                )

        state["related_achievements"] = related_achievements
    except Exception as error:
        _record_error(state, f"find_related_node failed: {error}")
    return state


async def extract_node(state: IngestionState) -> IngestionState:
    """Draft a single achievement from the cluster (with related ones as context)."""
    try:
        cluster = state.get("cluster") or []
        related_achievements = state.get("related_achievements") or []

        prompt = (
            "Raw entries in this cluster:\n\n"
            f"{_format_cluster(cluster)}\n"
            "Related existing achievements (for context only):\n"
            f"{_format_related(related_achievements)}\n"
        )
        draft = await call_llm_with_schema(
            prompt=prompt,
            system=EXTRACTOR_SYSTEM_PROMPT,
            output_schema=AchievementDraft,
        )
        # Store as JSON-safe dict (datetimes become strings) for the state.
        state["draft_achievement"] = draft.model_dump(mode="json")
    except Exception as error:
        _record_error(state, f"extract_node failed: {error}")
    return state


async def critic_node(state: IngestionState) -> IngestionState:
    """Review the current draft against the source entries."""
    try:
        cluster = state.get("cluster") or []
        draft = state.get("draft_achievement")
        if draft is None:
            raise ValueError("There is no draft achievement to critique.")

        prompt = (
            "Source entries:\n\n"
            f"{_format_cluster(cluster)}\n"
            "Draft achievement to review:\n"
            f"{_format_draft(draft)}\n"
        )
        critique = await call_llm_with_schema(
            prompt=prompt,
            system=CRITIC_SYSTEM_PROMPT,
            output_schema=Critique,
        )
        state["critique"] = _format_critique_text(critique)
        state["critique_passed"] = critique.passed
    except Exception as error:
        _record_error(state, f"critic_node failed: {error}")
    return state


async def refine_node(state: IngestionState) -> IngestionState:
    """Improve the draft using the critic's feedback."""
    # Count this attempt up front so the refine/critic loop always terminates,
    # even if the LLM call below fails.
    state["refinement_round"] = state.get("refinement_round", 0) + 1
    try:
        cluster = state.get("cluster") or []
        draft = state.get("draft_achievement")
        critique = state.get("critique") or ""
        if draft is None:
            raise ValueError("There is no draft achievement to refine.")

        prompt = (
            "Source entries:\n\n"
            f"{_format_cluster(cluster)}\n"
            "Current draft achievement:\n"
            f"{_format_draft(draft)}\n\n"
            "Critique to address:\n"
            f"{critique}\n"
        )
        improved_draft = await call_llm_with_schema(
            prompt=prompt,
            system=REFINER_SYSTEM_PROMPT,
            output_schema=AchievementDraft,
        )
        state["draft_achievement"] = improved_draft.model_dump(mode="json")
    except Exception as error:
        _record_error(state, f"refine_node failed: {error}")
    return state


async def persist_node(state: IngestionState) -> IngestionState:
    """Save the final draft, link its evidence, and mark entries processed."""
    try:
        draft_dict = state.get("draft_achievement")
        if draft_dict is None:
            raise ValueError("There is no draft achievement to persist.")

        draft = AchievementDraft.model_validate(draft_dict)
        user_id = _get_user_id(state)
        raw_entry_ids = state.get("raw_entry_ids") or []

        async with AsyncSessionLocal() as db:
            achievement = await create_achievement(
                db,
                user_id=user_id,
                title=draft.title,
                narrative=draft.narrative,
                category=draft.category,
                skills=draft.skills,
                impact_summary=draft.impact_summary,
                started_at=draft.started_at,
                completed_at=draft.completed_at,
                confidence=draft.confidence,
                metadata={},
            )
            if raw_entry_ids:
                await link_evidence(
                    db, achievement.id, raw_entry_ids, role="primary"
                )
                await mark_processed(db, raw_entry_ids, user_id=user_id)
            await db.commit()

        state["final_achievement_id"] = achievement.id
    except Exception as error:
        _record_error(state, f"persist_node failed: {error}")
    return state
