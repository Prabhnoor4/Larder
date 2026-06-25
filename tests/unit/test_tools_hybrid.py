"""Tests for hybrid achievement search and its Reciprocal Rank Fusion helper."""

from unittest.mock import AsyncMock, patch

import app.tools.achievements as achievements_tools
from app.models import Achievement
from app.tools.achievements import _reciprocal_rank_fusion, search_achievements_hybrid


# --- Pure RRF tests (no database) -------------------------------------------


def test_rrf_ranks_documents_in_both_lists_highest():
    # Doc 1 sits at the top of both rankings, so it should win.
    fused = _reciprocal_rank_fusion([[1, 2, 3], [1, 3, 4]])
    assert fused[0] == 1


def test_rrf_includes_documents_from_any_ranking():
    fused = _reciprocal_rank_fusion([[1, 2], [3, 4]])
    assert set(fused) == {1, 2, 3, 4}


def test_rrf_orders_by_fused_score():
    # Doc 2 is rank 1 in list B and rank 2 in list A; doc 1 is rank 1 in A only.
    # Doc 2 appears in both lists, so it should outrank doc 1.
    fused = _reciprocal_rank_fusion([[1, 2], [2, 3]])
    assert fused[0] == 2


# --- DB-backed hybrid search test -------------------------------------------


async def test_hybrid_search_ranks_best_match_first(db_session):
    python_achievement = Achievement(
        user_id=1,
        title="Python pipeline",
        narrative="Built a python data pipeline",
        category="technical",
        skills=["python"],
        embedding=[1.0] + [0.0] * 1023,
    )
    leadership_achievement = Achievement(
        user_id=1,
        title="Led the team",
        narrative="Leadership and mentoring",
        category="leadership",
        skills=[],
        embedding=[0.0, 1.0] + [0.0] * 1022,
    )
    db_session.add_all([python_achievement, leadership_achievement])
    await db_session.flush()

    # Make the query embedding point at the python achievement's vector.
    with patch.object(
        achievements_tools.embedding_service,
        "embed_one",
        new=AsyncMock(return_value=[1.0] + [0.0] * 1023),
    ):
        results = await search_achievements_hybrid(
            db_session, query="python pipeline", user_id=1, limit=5
        )

    result_ids = [item.id for item in results]
    assert python_achievement.id in result_ids
    # It's the strongest match on both signals, so it should rank first.
    assert results[0].id == python_achievement.id
