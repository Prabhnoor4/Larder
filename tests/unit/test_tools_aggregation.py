"""Tests for the aggregation tools (need the database; LLM is mocked)."""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from app.models import Achievement
from app.tools.aggregation import SkillGapAnalysis, aggregate_skills, identify_gaps


async def test_aggregate_skills_counts_frequency_and_recency(db_session):
    older = Achievement(
        user_id=1,
        title="A",
        narrative="n",
        category="technical",
        skills=["python", "sql"],
        embedding=[0.0] * 1024,
        completed_at=datetime(2025, 1, 1, tzinfo=timezone.utc),
    )
    newer = Achievement(
        user_id=1,
        title="B",
        narrative="n",
        category="technical",
        skills=["python"],
        embedding=[0.0] * 1024,
        completed_at=datetime(2025, 6, 1, tzinfo=timezone.utc),
    )
    db_session.add_all([older, newer])
    await db_session.flush()

    summary = await aggregate_skills(db_session, user_id=1)
    by_skill = {item["skill"]: item for item in summary}

    assert by_skill["python"]["frequency"] == 2
    assert by_skill["sql"]["frequency"] == 1
    # python's most recent use is the newer achievement's date.
    assert by_skill["python"]["last_used"] == datetime(2025, 6, 1, tzinfo=timezone.utc)
    # Most frequent skill comes first.
    assert summary[0]["skill"] == "python"


async def test_identify_gaps_returns_llm_analysis(db_session):
    analysis = SkillGapAnalysis(
        strengths=["python"],
        gaps=["leadership"],
        suggested_focus=["mentoring"],
        summary="Solid technically; grow leadership.",
    )
    with patch(
        "app.tools.aggregation.call_llm_with_schema",
        new=AsyncMock(return_value=analysis),
    ):
        result = await identify_gaps(db_session, user_id=1, target_role="Staff Engineer")

    assert result["target_role"] == "Staff Engineer"
    assert result["gaps"] == ["leadership"]
    assert result["strengths"] == ["python"]
