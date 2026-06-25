"""Tests for the drafting tools. LLM and retrieval are mocked (no DB needed)."""

from unittest.mock import AsyncMock, MagicMock, patch

from app.tools.drafting import (
    StarStories,
    StarStory,
    draft_resume_bullets,
    find_star_examples,
)


def _fake_achievement(achievement_id: int) -> MagicMock:
    """A stand-in achievement with the attributes the formatter reads."""
    return MagicMock(
        id=achievement_id,
        title="Did a thing",
        narrative="Narrative.",
        category="technical",
        skills=["python"],
        impact_summary=None,
    )


async def test_find_star_examples_formats_stories():
    stories = StarStories(
        stories=[
            StarStory(
                achievement_id=1,
                title="Did a thing",
                situation="s",
                task="t",
                action="a",
                result="r",
            )
        ]
    )
    with patch(
        "app.tools.drafting.search_achievements_hybrid",
        new=AsyncMock(return_value=[_fake_achievement(1)]),
    ), patch(
        "app.tools.drafting.call_llm_with_schema",
        new=AsyncMock(return_value=stories),
    ):
        result = await find_star_examples(MagicMock(), theme="debugging", user_id=1)

    assert isinstance(result, list)
    assert result[0]["situation"] == "s"


async def test_find_star_examples_empty_when_no_matches():
    with patch(
        "app.tools.drafting.search_achievements_hybrid",
        new=AsyncMock(return_value=[]),
    ):
        result = await find_star_examples(MagicMock(), theme="nothing", user_id=1)

    assert result == []


async def test_draft_resume_bullets_empty_when_no_ids():
    # No ids means nothing to draft — short-circuits before any DB/LLM call.
    result = await draft_resume_bullets(MagicMock(), [], user_id=1)
    assert result == []
