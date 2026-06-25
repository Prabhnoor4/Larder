"""Database tools for creating, updating, and searching achievements.

These functions also keep each achievement's semantic-search embedding in sync,
generating it from the title and narrative via the EmbeddingService.
"""

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Achievement
from app.services.embeddings import embedding_service

# Standard constant for Reciprocal Rank Fusion (controls how quickly the
# contribution of lower-ranked results decays).
RRF_K = 60

# How many candidates to pull from each ranking before fusing them.
HYBRID_CANDIDATE_POOL = 50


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


def _build_filter_conditions(user_id: int, filters: dict[str, Any]) -> list[Any]:
    """Build WHERE conditions for a hybrid search from an optional filters dict."""
    conditions = [Achievement.user_id == user_id]
    if filters.get("status"):
        conditions.append(Achievement.status == filters["status"])
    if filters.get("category"):
        conditions.append(Achievement.category == filters["category"])
    if filters.get("skills"):
        # Array overlap: keep achievements sharing at least one of these skills.
        conditions.append(Achievement.skills.overlap(filters["skills"]))
    return conditions


def _reciprocal_rank_fusion(rankings: list[list[int]], k: int = RRF_K) -> list[int]:
    """Fuse several ranked id lists into one, using Reciprocal Rank Fusion.

    Each document scores 1 / (k + rank) for every ranking it appears in (rank is
    1-based), and documents are returned sorted by total score, highest first.

    Args:
        rankings: One list of document ids per ranking, each already ordered
            best-first.
        k: The RRF constant (60 is the standard default).

    Returns:
        Document ids ordered from most to least relevant.
    """
    scores: dict[int, float] = {}
    for ranking in rankings:
        for position, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + position)

    # Sort ids by their fused score, highest first.
    return sorted(scores, key=lambda doc_id: scores[doc_id], reverse=True)


async def search_achievements_hybrid(
    db: AsyncSession,
    query: str,
    user_id: int,
    filters: Optional[dict[str, Any]] = None,
    limit: int = 10,
) -> list[Achievement]:
    """Search achievements using both semantic and full-text ranking.

    Runs a pgvector cosine-similarity search and a Postgres full-text search,
    then combines their rankings with Reciprocal Rank Fusion so results that
    score well on either signal rise to the top.

    Args:
        db: Database session.
        query: The free-text search query.
        user_id: Owner of the achievements to search.
        filters: Optional filters (status, category, skills).
        limit: Maximum number of results to return.

    Returns:
        The most relevant achievements, best match first.
    """
    filters = filters or {}
    base_conditions = _build_filter_conditions(user_id, filters)

    # Ranking 1: semantic similarity via the embedding vector.
    query_vector = await embedding_service.embed_one(query)
    vector_query = (
        select(Achievement.id)
        .where(*base_conditions, Achievement.embedding.is_not(None))
        .order_by(Achievement.embedding.cosine_distance(query_vector))
        .limit(HYBRID_CANDIDATE_POOL)
    )
    vector_ids = [row[0] for row in (await db.execute(vector_query)).all()]

    # Ranking 2: full-text relevance via ts_rank against the search_text column.
    text_query = func.plainto_tsquery("english", query)
    fulltext_query = (
        select(Achievement.id)
        .where(*base_conditions, Achievement.search_text.op("@@")(text_query))
        .order_by(func.ts_rank(Achievement.search_text, text_query).desc())
        .limit(HYBRID_CANDIDATE_POOL)
    )
    fulltext_ids = [row[0] for row in (await db.execute(fulltext_query)).all()]

    fused_ids = _reciprocal_rank_fusion([vector_ids, fulltext_ids])[:limit]
    if not fused_ids:
        return []

    # Load the chosen achievements, then return them in fused-score order.
    result = await db.execute(
        select(Achievement).where(Achievement.id.in_(fused_ids))
    )
    achievements_by_id = {item.id: item for item in result.scalars().all()}
    return [achievements_by_id[doc_id] for doc_id in fused_ids if doc_id in achievements_by_id]
