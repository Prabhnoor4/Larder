"""Unit tests for the ingestion nodes. The LLM call is mocked (no DB needed)."""

from unittest.mock import AsyncMock, patch

from app.agents.ingestion.nodes import critic_node, extract_node, refine_node
from app.agents.ingestion.schemas import AchievementDraft, Critique

# Where the nodes look up the LLM helper — patch it here.
LLM_TARGET = "app.agents.ingestion.nodes.call_llm_with_schema"


def _state(**overrides) -> dict:
    """Build a minimal IngestionState for testing, with optional overrides."""
    base = {
        "raw_entry_ids": [1],
        "cluster": [
            {
                "id": 1,
                "user_id": 1,
                "content": "Shipped the login flow",
                "tags": ["python"],
                "source": "journal",
                "metadata": {},
            }
        ],
        "related_achievements": [],
        "draft_achievement": None,
        "critique": None,
        "critique_passed": False,
        "refinement_round": 0,
        "final_achievement_id": None,
        "errors": [],
    }
    base.update(overrides)
    return base


async def test_extract_node_populates_draft():
    draft = AchievementDraft(
        title="Shipped login", narrative="I built it.", category="technical", skills=["python"]
    )
    with patch(LLM_TARGET, new=AsyncMock(return_value=draft)):
        result = await extract_node(_state())

    assert result["draft_achievement"]["title"] == "Shipped login"
    assert result["errors"] == []


async def test_critic_node_sets_passed_and_critique_text():
    critique = Critique(passed=True, issues=[], suggestions=[])
    draft = {"title": "T", "narrative": "N", "category": "technical", "skills": []}
    with patch(LLM_TARGET, new=AsyncMock(return_value=critique)):
        result = await critic_node(_state(draft_achievement=draft))

    assert result["critique_passed"] is True
    assert isinstance(result["critique"], str)


async def test_node_records_error_instead_of_crashing():
    # The LLM call blowing up must not raise out of the node.
    with patch(LLM_TARGET, new=AsyncMock(side_effect=Exception("llm down"))):
        result = await extract_node(_state())

    assert result["draft_achievement"] is None
    assert any("extract_node failed" in message for message in result["errors"])


async def test_refine_node_updates_draft_and_counts_the_round():
    improved = AchievementDraft(
        title="Better title", narrative="Better.", category="technical", skills=[]
    )
    draft = {"title": "T", "narrative": "N", "category": "technical", "skills": []}
    state = _state(draft_achievement=draft, critique="fix the title", refinement_round=0)

    with patch(LLM_TARGET, new=AsyncMock(return_value=improved)):
        result = await refine_node(state)

    assert result["draft_achievement"]["title"] == "Better title"
    assert result["refinement_round"] == 1


async def test_refine_node_counts_the_round_even_on_failure():
    # The round must advance even when refining fails, so the loop terminates.
    draft = {"title": "T", "narrative": "N", "category": "technical", "skills": []}
    state = _state(draft_achievement=draft, refinement_round=0)

    with patch(LLM_TARGET, new=AsyncMock(side_effect=Exception("llm down"))):
        result = await refine_node(state)

    assert result["refinement_round"] == 1
    assert any("refine_node failed" in message for message in result["errors"])
