"""The ingestion agent as a compiled LangGraph, plus entry-point functions.

Graph flow:

    START -> find_related -> extract -> critic
    critic -> persist           (if the critique passed, or we're out of rounds)
           -> refine -> critic   (otherwise: refine and review again)
    persist -> END
"""

import logging
from typing import Any, cast

from langgraph.graph import END, START, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.ingestion.nodes import (
    critic_node,
    extract_node,
    find_related_node,
    persist_node,
    refine_node,
)
from app.agents.shared.state import IngestionState
from app.models import RawEntry
from app.tools.entries import cluster_by_temporal_and_tags, list_unprocessed_entries

logger = logging.getLogger("career_memory.ingestion")

# Stop refining after this many rounds, even if the critic still isn't happy.
MAX_REFINEMENT_ROUNDS = 2


def route_after_critic(state: IngestionState) -> str:
    """Decide where to go after the critic runs.

    Returns "persist" if the draft passed or we've hit the refinement limit,
    otherwise "refine" to try improving the draft again.
    """
    critique_passed = state.get("critique_passed", False)
    refinement_round = state.get("refinement_round", 0)
    if critique_passed or refinement_round >= MAX_REFINEMENT_ROUNDS:
        return "persist"
    return "refine"


def _build_graph() -> Any:
    """Build and compile the ingestion StateGraph."""
    builder = StateGraph(IngestionState)

    builder.add_node("find_related", find_related_node)
    builder.add_node("extract", extract_node)
    builder.add_node("critic", critic_node)
    builder.add_node("refine", refine_node)
    builder.add_node("persist", persist_node)

    builder.add_edge(START, "find_related")
    builder.add_edge("find_related", "extract")
    builder.add_edge("extract", "critic")
    # After the critic, branch to either persist or refine.
    builder.add_conditional_edges(
        "critic",
        route_after_critic,
        {"persist": "persist", "refine": "refine"},
    )
    # Refining always loops back through the critic.
    builder.add_edge("refine", "critic")
    builder.add_edge("persist", END)

    return builder.compile()


# The compiled graph, ready to invoke.
ingestion_graph = _build_graph()


def _entry_to_dict(entry: RawEntry) -> dict[str, Any]:
    """Serialize a RawEntry into the plain dict the graph nodes expect."""
    return {
        "id": entry.id,
        "user_id": entry.user_id,
        "content": entry.content,
        "tags": entry.tags,
        "source": entry.source,
        "metadata": entry.metadata_,
    }


def _build_initial_state(cluster_entries: list[RawEntry]) -> IngestionState:
    """Build the starting IngestionState for a single cluster."""
    return {
        "raw_entry_ids": [entry.id for entry in cluster_entries],
        "cluster": [_entry_to_dict(entry) for entry in cluster_entries],
        "related_achievements": [],
        "draft_achievement": None,
        "critique": None,
        "critique_passed": False,
        "refinement_round": 0,
        "final_achievement_id": None,
        "errors": [],
    }


async def run_ingestion_for_cluster(
    db: AsyncSession, cluster_entries: list[RawEntry]
) -> int | None:
    """Run the ingestion graph for one cluster of entries.

    Note: the graph's nodes each open their own database session, so `db` isn't
    used directly here — it's accepted so callers can manage the surrounding
    transaction consistently with `run_ingestion_for_user`.

    Args:
        db: Database session (used by the calling context, not the graph nodes).
        cluster_entries: The entries that make up this cluster.

    Returns:
        The created achievement's id, or None if ingestion didn't produce one.
    """
    if not cluster_entries:
        return None

    initial_state = _build_initial_state(cluster_entries)
    final_state = await ingestion_graph.ainvoke(initial_state)
    return cast("int | None", final_state.get("final_achievement_id"))


async def run_ingestion_for_user(db: AsyncSession, user_id: int = 1) -> dict[str, Any]:
    """Run ingestion across all of a user's unprocessed entries.

    Lists unprocessed entries, clusters them, and runs the graph on each cluster.

    Args:
        db: Database session.
        user_id: The user whose entries to process.

    Returns:
        A summary dict with `clusters_processed`, `achievements_created`, and
        `errors` (a list of human-readable failure messages).
    """
    unprocessed_entries = await list_unprocessed_entries(db, user_id=user_id)
    clusters = await cluster_by_temporal_and_tags(unprocessed_entries)

    clusters_processed = 0
    achievements_created = 0
    error_messages = []

    for cluster in clusters:
        clusters_processed += 1
        try:
            achievement_id = await run_ingestion_for_cluster(db, cluster)
        except Exception as error:
            message = f"Ingestion crashed for a cluster of {len(cluster)} entries: {error}"
            error_messages.append(message)
            logger.exception(message)
            continue

        if achievement_id is not None:
            achievements_created += 1
            logger.info(
                "Created achievement %s from a cluster of %d entries",
                achievement_id,
                len(cluster),
            )
        else:
            message = f"Cluster of {len(cluster)} entries produced no achievement"
            error_messages.append(message)
            logger.warning(message)

    return {
        "clusters_processed": clusters_processed,
        "achievements_created": achievements_created,
        "errors": error_messages,
    }
