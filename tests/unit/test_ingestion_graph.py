"""Unit tests for the ingestion graph routing and orchestration.

These avoid the real graph run (which needs the LLM and DB) and instead test the
routing decision and the per-user orchestration with its dependencies mocked.
"""

from unittest.mock import AsyncMock, MagicMock, patch

from app.agents.ingestion.graph import (
    ingestion_graph,
    route_after_critic,
    run_ingestion_for_user,
)


def test_route_persists_when_critique_passed():
    state = {"critique_passed": True, "refinement_round": 0}
    assert route_after_critic(state) == "persist"


def test_route_refines_when_failed_and_under_limit():
    state = {"critique_passed": False, "refinement_round": 1}
    assert route_after_critic(state) == "refine"


def test_route_persists_when_refinement_limit_reached():
    # Even if it hasn't passed, two rounds is the cap — persist what we have.
    state = {"critique_passed": False, "refinement_round": 2}
    assert route_after_critic(state) == "persist"


def test_graph_compiled():
    # The exported graph should be a compiled, invokable object.
    assert ingestion_graph is not None
    assert hasattr(ingestion_graph, "ainvoke")


async def test_run_ingestion_for_user_summarizes_results():
    # Two clusters: the first creates an achievement, the second creates none.
    clusters = [[MagicMock()], [MagicMock()]]

    with patch(
        "app.agents.ingestion.graph.list_unprocessed_entries",
        new=AsyncMock(return_value=[MagicMock(), MagicMock()]),
    ), patch(
        "app.agents.ingestion.graph.cluster_by_temporal_and_tags",
        new=AsyncMock(return_value=clusters),
    ), patch(
        "app.agents.ingestion.graph.run_ingestion_for_cluster",
        new=AsyncMock(side_effect=[101, None]),
    ):
        summary = await run_ingestion_for_user(MagicMock(), user_id=1)

    assert summary["clusters_processed"] == 2
    assert summary["achievements_created"] == 1
    # The cluster that produced nothing should be reported as an error.
    assert len(summary["errors"]) == 1
