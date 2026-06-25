"""Aggregation tools for the conversation agent.

These combine database retrieval with LLM synthesis so the agent can answer a
question like "what are my skill gaps for a staff engineer role?" in a single
call instead of retrieving and reasoning over multiple turns.
"""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.shared.llm_node import call_llm_with_schema
from app.models import Achievement

GAP_ANALYSIS_SYSTEM_PROMPT = """\
You are a career coach analyzing someone's skill profile against a target role.

You are given the skills the person has demonstrated (with how often they appear
in their achievements) and, optionally, a target role they're aiming for.

Compare their current profile to what the target role typically requires:
- Identify their genuine strengths (skills they clearly demonstrate).
- Identify gaps (skills the role needs that are missing or thin).
- Suggest concrete areas to focus on next.

Ground your analysis in the skills provided. If no target role is given, give
general guidance based on the shape of their profile. Be specific and honest,
not generically encouraging.
"""


class SkillGapAnalysis(BaseModel):
    """Structured result of comparing a skill profile to a target role."""

    strengths: list[str]
    gaps: list[str]
    suggested_focus: list[str]
    summary: str


async def aggregate_skills(
    db: AsyncSession, user_id: int, since_date: Optional[datetime] = None
) -> list[dict[str, Any]]:
    """Summarize a user's skills by how often and how recently they appear.

    Args:
        db: Database session.
        user_id: Owner of the achievements.
        since_date: If given, only consider achievements on or after this date.

    Returns:
        A list of {"skill", "frequency", "last_used"} dicts, most frequent first.
    """
    # An achievement's "date" is when it was completed, or failing that, created.
    effective_date = func.coalesce(Achievement.completed_at, Achievement.created_at)

    conditions = [Achievement.user_id == user_id]
    if since_date:
        conditions.append(effective_date >= since_date)

    rows = (
        await db.execute(select(Achievement.skills, effective_date).where(*conditions))
    ).all()

    # Tally how often each skill appears and the most recent date we saw it.
    frequency: dict[str, int] = {}
    last_used: dict[str, datetime] = {}
    for skills, achievement_date in rows:
        for skill in skills or []:
            frequency[skill] = frequency.get(skill, 0) + 1
            if skill not in last_used or (
                achievement_date and achievement_date > last_used[skill]
            ):
                last_used[skill] = achievement_date

    skill_summaries: list[dict[str, Any]] = [
        {"skill": skill, "frequency": count, "last_used": last_used[skill]}
        for skill, count in frequency.items()
    ]
    # Most-used skills first; break ties alphabetically for stable output.
    skill_summaries.sort(key=lambda item: (-item["frequency"], item["skill"]))
    return skill_summaries


async def identify_gaps(
    db: AsyncSession, user_id: int, target_role: Optional[str] = None
) -> dict[str, Any]:
    """Compare a user's skill profile to a target role and suggest focus areas.

    Args:
        db: Database session.
        user_id: Owner of the achievements.
        target_role: Free-text target role (e.g. "Staff Engineer"). Optional.

    Returns:
        A dict with target_role, strengths, gaps, suggested_focus, and summary.
    """
    skills = await aggregate_skills(db, user_id)

    # Show the model each skill with its frequency, e.g. "python (5x)".
    skill_lines = [f"- {item['skill']} ({item['frequency']}x)" for item in skills]
    profile_text = "\n".join(skill_lines) if skill_lines else "(no skills recorded yet)"

    prompt = (
        f"Target role: {target_role or 'not specified'}\n\n"
        f"Current demonstrated skills:\n{profile_text}\n"
    )
    analysis = await call_llm_with_schema(
        prompt=prompt,
        system=GAP_ANALYSIS_SYSTEM_PROMPT,
        output_schema=SkillGapAnalysis,
    )

    result = analysis.model_dump()
    # Echo the target role back so callers don't have to track it separately.
    result["target_role"] = target_role
    return result
