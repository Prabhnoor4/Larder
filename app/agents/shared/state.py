"""Shared state for the ingestion agent graph.

This TypedDict is the object that flows between LangGraph nodes. Each node reads
the fields it needs and writes the fields it produces.
"""

from typing import Any, Optional, TypedDict


class IngestionState(TypedDict):
    """State passed between nodes of the ingestion agent."""

    # Input: the raw entries this run should turn into an achievement.
    raw_entry_ids: list[int]

    # The entries being worked on, as plain dicts (one per entry).
    cluster: list[dict[str, Any]]

    # Existing achievements that this cluster might update instead of creating new.
    related_achievements: list[dict[str, Any]]

    # The achievement currently being drafted/refined.
    draft_achievement: Optional[dict[str, Any]]

    # The critic's feedback on the current draft.
    critique: Optional[str]

    # Whether the latest draft passed the critic.
    critique_passed: bool

    # How many refinement passes have run (capped at 2).
    refinement_round: int

    # The id of the achievement once it has been saved.
    final_achievement_id: Optional[int]

    # Any errors collected during the run.
    errors: list[str]
