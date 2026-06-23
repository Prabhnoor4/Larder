"""Database tools for creating, updating, and searching achievements.

These functions also keep each achievement's semantic-search embedding in sync,
generating it from the title and narrative via the EmbeddingService.
"""

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Achievement
from app.services.embeddings import embedding_service


async def _embed_achievement_text(title: str, narrative: str) -> list[float]:
    """Build the embedding for an achievement from its title and narrative."""
    return await embedding_service.embed_one(f"{title} {narrative}")


async def create_achievement(
    db: AsyncSession,
    user_id: int,
    title: str,
    narrative: str,
    category: str,
    skills: list[str],
    impact_summary: Optional[str] = None,
    started_at: Optional[datetime] = None,
    completed_at: Optional[datetime] = None,
    confidence: Optional[float] = None,
    metadata: Optional[dict[str, Any]] = None,
) -> Achievement:
    """Create an achievement and store its semantic-search embedding.

    Args:
        db: Database session.
        user_id: Owner of the achievement.
        title: Short achievement title.
        narrative: Full narrative description.
        category: One of the achievement categories (e.g. 'technical').
        skills: Skills demonstrated.
        impact_summary: Optional summary of the impact.
        started_at: Optional start time.
        completed_at: Optional completion time.
        confidence: Optional confidence score.
        metadata: Optional extra metadata.

    Returns:
        The newly created Achievement.
    """
    achievement = Achievement(
        user_id=user_id,
        title=title,
        narrative=narrative,
        category=category,
        skills=skills,
        impact_summary=impact_summary,
        started_at=started_at,
        completed_at=completed_at,
        confidence=confidence,
        metadata_=metadata or {},
        embedding=await _embed_achievement_text(title, narrative),
    )
    db.add(achievement)
    await db.flush()
    await db.refresh(achievement)
    return achievement


async def get_achievement(
    db: AsyncSession, achievement_id: int, user_id: int
) -> Achievement | None:
    """Fetch a single achievement by ID, scoped to the given user."""
    query = select(Achievement).where(
        Achievement.id == achievement_id, Achievement.user_id == user_id
    )
    result = await db.execute(query)
    return result.scalar_one_or_none()


async def update_achievement(
    db: AsyncSession, achievement_id: int, user_id: int, **fields: Any
) -> Achievement:
    """Update fields on an achievement, re-embedding if the text changed.

    Args:
        db: Database session.
        achievement_id: ID of the achievement to update.
        user_id: Owner of the achievement.
        **fields: Columns to update. Pass `metadata=` to update the JSON column.

    Returns:
        The updated Achievement.

    Raises:
        ValueError: If the achievement doesn't exist for this user.
    """
    achievement = await get_achievement(db, achievement_id, user_id)
    if achievement is None:
        raise ValueError(
            f"Achievement {achievement_id} not found for user {user_id}"
        )

    # `metadata` maps to the metadata_ column (metadata is reserved by SQLAlchemy).
    if "metadata" in fields:
        achievement.metadata_ = fields.pop("metadata")

    for field_name, value in fields.items():
        setattr(achievement, field_name, value)

    # The embedding is derived from title + narrative, so only re-embed when
    # one of those actually changed.
    if "title" in fields or "narrative" in fields:
        achievement.embedding = await _embed_achievement_text(
            achievement.title, achievement.narrative
        )

    await db.flush()
    await db.refresh(achievement)
    return achievement


async def find_related_achievements(
    db: AsyncSession, query_text: str, user_id: int, limit: int = 5
) -> list[Achievement]:
    """Find a user's achievements most similar to the query text.

    Uses cosine similarity on the stored embeddings (closest first).

    Args:
        db: Database session.
        query_text: Free text to search for.
        user_id: Owner of the achievements to search.
        limit: Maximum number of results.

    Returns:
        Achievements ordered from most to least similar.
    """
    query_vector = await embedding_service.embed_one(query_text)
    query = (
        select(Achievement)
        .where(
            Achievement.user_id == user_id,
            Achievement.embedding.is_not(None),
        )
        .order_by(Achievement.embedding.cosine_distance(query_vector))
        .limit(limit)
    )
    result = await db.execute(query)
    return list(result.scalars().all())
