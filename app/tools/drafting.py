"""Drafting tools for the conversation agent.

Each tool retrieves the relevant achievements and then makes a single LLM call
to synthesize them into a finished artifact (resume bullets, a review narrative,
or STAR stories), so the agent can treat it as one "verb".
"""

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.shared.llm_node import call_llm_with_schema
from app.models import Achievement
from app.tools.achievements import search_achievements_hybrid

RESUME_SYSTEM_PROMPT = """\
You write resume bullet points from a person's achievements.

Rules:
- Start each bullet with a strong action verb.
- Keep each bullet to one line, focused on impact.
- Only use facts and numbers present in the source achievements — never invent
  metrics.
- Match the requested tone.
"""

REVIEW_SYSTEM_PROMPT = """\
You write a performance self-review narrative from a person's achievements.

Rules:
- Write in the first person, in a confident but factual tone.
- Ground every claim in the provided achievements; do not invent work or numbers.
- If asked to break down by category, organize the narrative under clear
  category headings.
"""

STAR_SYSTEM_PROMPT = """\
You turn achievements into STAR-method stories (Situation, Task, Action, Result).

Rules:
- Each story must map to one of the provided achievements.
- Fill in Situation, Task, Action, and Result using only what the achievement
  supports — never invent details or numbers.
- Keep each part concise (1-3 sentences).
"""

PROMO_PACKET_SYSTEM_PROMPT = """\
You write a promotion case document from a person's achievements.

Organize the case by competency area (e.g. Technical Execution, Leadership,
Cross-Functional Impact, Business Impact). For each competency:
- Summarize how the person demonstrated it.
- List the specific achievements that serve as evidence.

Rules:
- Use only the provided achievements; never invent work, numbers, or outcomes.
- Write a short overall overview first, then the competency sections.
- Only include competencies the achievements actually support.
"""


class ResumeBullets(BaseModel):
    """A set of resume bullet points."""

    bullets: list[str]


class ReviewNarrative(BaseModel):
    """A performance-review narrative."""

    narrative: str


class StarStory(BaseModel):
    """A single STAR-method story built from one achievement."""

    achievement_id: Optional[int] = None
    title: str
    situation: str
    task: str
    action: str
    result: str


class StarStories(BaseModel):
    """A collection of STAR stories."""

    stories: list[StarStory]


class CompetencySection(BaseModel):
    """One competency area of a promotion case."""

    competency: str
    summary: str
    highlights: list[str]


class PromoPacket(BaseModel):
    """A promotion case, organized by competency area."""

    overview: str
    sections: list[CompetencySection]


def _format_achievements(achievements: list[Achievement]) -> str:
    """Render achievements as readable text for an LLM prompt."""
    sections = []
    for achievement in achievements:
        skills = ", ".join(achievement.skills or [])
        sections.append(
            f"Achievement #{achievement.id}: {achievement.title}\n"
            f"Category: {achievement.category}\n"
            f"Skills: {skills}\n"
            f"Narrative: {achievement.narrative}\n"
            f"Impact: {achievement.impact_summary or 'n/a'}\n"
        )
    return "\n".join(sections)


async def _get_achievements_by_ids(
    db: AsyncSession, achievement_ids: list[int], user_id: int
) -> list[Achievement]:
    """Fetch the given achievements that belong to the user."""
    if not achievement_ids:
        return []
    query = select(Achievement).where(
        Achievement.id.in_(achievement_ids),
        Achievement.user_id == user_id,
    )
    return list((await db.execute(query)).scalars().all())


async def draft_resume_bullets(
    db: AsyncSession,
    achievement_ids: list[int],
    user_id: int,
    tone: str = "professional",
    count: int = 5,
) -> list[str]:
    """Turn a set of achievements into resume bullet points.

    Args:
        db: Database session.
        achievement_ids: Achievements to draw from.
        user_id: Owner of the achievements.
        tone: Desired tone (e.g. "professional", "concise").
        count: How many bullets to produce.

    Returns:
        A list of resume bullet strings.
    """
    achievements = await _get_achievements_by_ids(db, achievement_ids, user_id)
    if not achievements:
        return []

    prompt = (
        f"Tone: {tone}\n"
        f"Write {count} resume bullet points from these achievements:\n\n"
        f"{_format_achievements(achievements)}"
    )
    result = await call_llm_with_schema(
        prompt=prompt, system=RESUME_SYSTEM_PROMPT, output_schema=ResumeBullets
    )
    # Cap at the requested count in case the model returns extras.
    return result.bullets[:count]


async def draft_review_narrative(
    db: AsyncSession,
    start_date: datetime,
    end_date: datetime,
    user_id: int,
    category_breakdown: bool = True,
) -> str:
    """Draft a performance-review narrative for a date range.

    Args:
        db: Database session.
        start_date: Start of the review period.
        end_date: End of the review period.
        user_id: Owner of the achievements.
        category_breakdown: Whether to organize the narrative by category.

    Returns:
        The review narrative text.
    """
    effective_date = func.coalesce(Achievement.completed_at, Achievement.created_at)
    query = select(Achievement).where(
        Achievement.user_id == user_id,
        effective_date >= start_date,
        effective_date <= end_date,
    )
    achievements = list((await db.execute(query)).scalars().all())
    if not achievements:
        return "No achievements were recorded in this period."

    breakdown_instruction = (
        "Break the narrative down by category."
        if category_breakdown
        else "Write the narrative as a single flowing summary."
    )
    prompt = (
        f"Review period: {start_date.date()} to {end_date.date()}\n"
        f"{breakdown_instruction}\n\n"
        f"Achievements:\n\n{_format_achievements(achievements)}"
    )
    result = await call_llm_with_schema(
        prompt=prompt, system=REVIEW_SYSTEM_PROMPT, output_schema=ReviewNarrative
    )
    return result.narrative


async def find_star_examples(
    db: AsyncSession, theme: str, user_id: int, count: int = 3
) -> list[dict[str, Any]]:
    """Find achievements matching a theme and format them as STAR stories.

    Args:
        db: Database session.
        theme: A behavioral theme (e.g. "debugging", "leadership").
        user_id: Owner of the achievements.
        count: How many stories to return.

    Returns:
        A list of STAR story dicts.
    """
    # Retrieve the best-matching achievements for the theme, then synthesize.
    achievements = await search_achievements_hybrid(
        db, query=theme, user_id=user_id, limit=count
    )
    if not achievements:
        return []

    prompt = (
        f"Behavioral theme: {theme}\n"
        f"Create up to {count} STAR stories from these achievements:\n\n"
        f"{_format_achievements(achievements)}"
    )
    result = await call_llm_with_schema(
        prompt=prompt, system=STAR_SYSTEM_PROMPT, output_schema=StarStories
    )
    # Return plain dicts so the agent/serializer doesn't depend on our models.
    return [story.model_dump() for story in result.stories]


def _promo_packet_to_markdown(packet: PromoPacket) -> str:
    """Render a promotion case as a Markdown document."""
    lines = ["# Promotion Case", "", packet.overview, ""]
    for section in packet.sections:
        lines.append(f"## {section.competency}")
        lines.append(section.summary)
        lines.append("")
        for highlight in section.highlights:
            lines.append(f"- {highlight}")
        lines.append("")
    return "\n".join(lines)


async def draft_promo_packet(
    db: AsyncSession,
    start_date: datetime,
    end_date: datetime,
    user_id: int,
) -> str:
    """Build a promotion case document from a date range, by competency area.

    Args:
        db: Database session.
        start_date: Start of the period to cover.
        end_date: End of the period to cover.
        user_id: Owner of the achievements.

    Returns:
        The promotion case as a Markdown string.
    """
    effective_date = func.coalesce(Achievement.completed_at, Achievement.created_at)
    query = select(Achievement).where(
        Achievement.user_id == user_id,
        effective_date >= start_date,
        effective_date <= end_date,
    )
    achievements = list((await db.execute(query)).scalars().all())
    if not achievements:
        return "# Promotion Case\n\nNo achievements were recorded in this period."

    prompt = (
        f"Period: {start_date.date()} to {end_date.date()}\n"
        f"Build a promotion case from these achievements:\n\n"
        f"{_format_achievements(achievements)}"
    )
    packet = await call_llm_with_schema(
        prompt=prompt, system=PROMO_PACKET_SYSTEM_PROMPT, output_schema=PromoPacket
    )
    return _promo_packet_to_markdown(packet)
