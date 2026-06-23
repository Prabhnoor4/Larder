"""Unit tests for the achievement tools.

These need the database (skip when Postgres is down). The EmbeddingService is
mocked so tests don't load the real sentence-transformers model.
"""

from unittest.mock import AsyncMock, patch

import app.tools.achievements as achievements_tools
from app.tools.achievements import (
    create_achievement,
    find_related_achievements,
    get_achievement,
    update_achievement,
)


def _fake_embed(text: str) -> list[float]:
    """Return a simple 1024-dim vector that depends on the text's topic."""
    text = text.lower()
    if "python" in text:
        direction = [1.0, 0.0]
    elif "leadership" in text:
        direction = [0.0, 1.0]
    else:
        direction = [0.5, 0.5]
    # Pad out to the 1024 dimensions the embedding column expects.
    return direction + [0.0] * 1022


def _patch_embedding(mock: AsyncMock):
    """Patch the embedding service used by the achievement tools."""
    return patch.object(achievements_tools.embedding_service, "embed_one", new=mock)


async def test_create_achievement_stores_embedding(db_session):
    with _patch_embedding(AsyncMock(side_effect=_fake_embed)):
        achievement = await create_achievement(
            db_session,
            user_id=1,
            title="Built Python pipeline",
            narrative="Designed and shipped a data pipeline.",
            category="technical",
            skills=["python", "etl"],
        )

    assert achievement.id > 0
    assert achievement.embedding is not None
    assert len(achievement.embedding) == 1024


async def test_update_reembeds_when_narrative_changes(db_session):
    mock = AsyncMock(side_effect=_fake_embed)
    with _patch_embedding(mock):
        achievement = await create_achievement(
            db_session,
            user_id=1,
            title="Title",
            narrative="Original narrative.",
            category="technical",
            skills=[],
        )
        calls_after_create = mock.call_count

        await update_achievement(
            db_session, achievement.id, user_id=1, narrative="A new narrative."
        )

    # Changing the narrative should trigger exactly one more embedding call.
    assert mock.call_count == calls_after_create + 1


async def test_update_skips_reembed_when_text_unchanged(db_session):
    mock = AsyncMock(side_effect=_fake_embed)
    with _patch_embedding(mock):
        achievement = await create_achievement(
            db_session,
            user_id=1,
            title="Title",
            narrative="Narrative.",
            category="technical",
            skills=[],
        )
        calls_after_create = mock.call_count

        # Only the category changes, so no re-embedding should happen.
        updated = await update_achievement(
            db_session, achievement.id, user_id=1, category="leadership"
        )

    assert updated.category == "leadership"
    assert mock.call_count == calls_after_create


async def test_find_related_orders_by_similarity(db_session):
    with _patch_embedding(AsyncMock(side_effect=_fake_embed)):
        await create_achievement(
            db_session,
            user_id=1,
            title="Built Python pipeline",
            narrative="python data work",
            category="technical",
            skills=[],
        )
        await create_achievement(
            db_session,
            user_id=1,
            title="Led the team",
            narrative="leadership and mentoring",
            category="leadership",
            skills=[],
        )

        results = await find_related_achievements(
            db_session, query_text="python optimization", user_id=1, limit=5
        )

    assert len(results) == 2
    # The Python-themed achievement should rank first.
    assert results[0].title == "Built Python pipeline"


async def test_get_achievement_is_scoped_by_user(db_session):
    with _patch_embedding(AsyncMock(side_effect=_fake_embed)):
        achievement = await create_achievement(
            db_session,
            user_id=1,
            title="Mine",
            narrative="My work.",
            category="technical",
            skills=[],
        )

    assert (await get_achievement(db_session, achievement.id, user_id=1)) is not None
    assert (await get_achievement(db_session, achievement.id, user_id=2)) is None
