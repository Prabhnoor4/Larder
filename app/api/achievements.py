"""API routes for reviewing and editing achievements."""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_db
from app.models import Achievement, EvidenceLink
from app.schemas.achievement import (
    AchievementList,
    AchievementRead,
    AchievementUpdate,
    EvidenceRead,
)
from app.tools.achievements import update_achievement

# user_id is hardcoded for now; multi-user support comes later.
DEFAULT_USER_ID = 1

router = APIRouter(prefix="/achievements", tags=["achievements"])


def to_read(
    achievement: Achievement, evidence: Optional[list[EvidenceRead]] = None
) -> AchievementRead:
    """Convert an Achievement row into its API response shape.

    The model stores the JSON column as `metadata_` (since `metadata` is
    reserved by SQLAlchemy), so we map it to `metadata` explicitly here.
    """
    return AchievementRead(
        id=achievement.id,
        user_id=achievement.user_id,
        title=achievement.title,
        narrative=achievement.narrative,
        category=achievement.category,
        skills=achievement.skills,
        impact_summary=achievement.impact_summary,
        started_at=achievement.started_at,
        completed_at=achievement.completed_at,
        status=achievement.status,
        confidence=achievement.confidence,
        metadata=achievement.metadata_,
        created_at=achievement.created_at,
        updated_at=achievement.updated_at,
        evidence=evidence or [],
    )


@router.get("/", response_model=AchievementList)
async def list_achievements(
    db: AsyncSession = Depends(get_db),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    status: Optional[str] = None,
    category: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    skills: Optional[list[str]] = Query(None),
    search: Optional[str] = None,
) -> AchievementList:
    """List achievements with optional filters, newest first."""
    # The "effective date" of an achievement: when it was completed, or failing
    # that, when it was created. Used for date filtering and ordering.
    effective_date = func.coalesce(Achievement.completed_at, Achievement.created_at)

    filters = [Achievement.user_id == DEFAULT_USER_ID]
    if status:
        filters.append(Achievement.status == status)
    if category:
        filters.append(Achievement.category == category)
    if start_date:
        filters.append(effective_date >= start_date)
    if end_date:
        filters.append(effective_date <= end_date)
    if skills:
        # Array overlap: keep achievements sharing at least one of these skills.
        filters.append(Achievement.skills.overlap(skills))
    if search:
        # Full-text search against the generated search_text tsvector column.
        filters.append(
            Achievement.search_text.op("@@")(func.plainto_tsquery("english", search))
        )

    count_query = select(func.count()).select_from(Achievement).where(*filters)
    list_query = (
        select(Achievement)
        .where(*filters)
        .order_by(effective_date.desc())
        .offset(skip)
        .limit(limit)
    )

    total = await db.scalar(count_query)
    result = await db.execute(list_query)
    achievements = result.scalars().all()

    return AchievementList(
        items=[to_read(achievement) for achievement in achievements],
        total=total or 0,
    )


async def _load_achievement(db: AsyncSession, achievement_id: int) -> Achievement:
    """Fetch an achievement for the default user or raise 404."""
    query = select(Achievement).where(
        Achievement.id == achievement_id,
        Achievement.user_id == DEFAULT_USER_ID,
    )
    achievement = (await db.execute(query)).scalar_one_or_none()
    if achievement is None:
        raise HTTPException(status_code=404, detail="Achievement not found")
    return achievement


@router.get("/{achievement_id}", response_model=AchievementRead)
async def get_achievement_detail(
    achievement_id: int,
    db: AsyncSession = Depends(get_db),
) -> AchievementRead:
    """Return a single achievement together with its supporting evidence."""
    achievement = await _load_achievement(db, achievement_id)

    # Load the evidence links and their raw entries in one go.
    links_query = (
        select(EvidenceLink)
        .where(EvidenceLink.achievement_id == achievement_id)
        .options(selectinload(EvidenceLink.raw_entry))
        .order_by(EvidenceLink.id)
    )
    links = (await db.execute(links_query)).scalars().all()

    evidence = [
        EvidenceRead(
            evidence_link_id=link.id,
            role=link.role,
            raw_entry_id=link.raw_entry_id,
            content=link.raw_entry.content,
            source=link.raw_entry.source,
            created_at=link.raw_entry.created_at,
        )
        for link in links
    ]
    return to_read(achievement, evidence=evidence)


@router.patch("/{achievement_id}", response_model=AchievementRead)
async def update_achievement_fields(
    achievement_id: int,
    payload: AchievementUpdate,
    db: AsyncSession = Depends(get_db),
) -> AchievementRead:
    """Update editable fields. Re-embeds automatically if title/narrative change."""
    # Only send fields the client actually provided.
    fields = payload.model_dump(exclude_unset=True)
    if not fields:
        # Nothing to change — just return the current state.
        return to_read(await _load_achievement(db, achievement_id))

    try:
        achievement = await update_achievement(
            db, achievement_id, user_id=DEFAULT_USER_ID, **fields
        )
    except ValueError:
        raise HTTPException(status_code=404, detail="Achievement not found")
    return to_read(achievement)


@router.post("/{achievement_id}/approve", response_model=AchievementRead)
async def approve_achievement(
    achievement_id: int,
    db: AsyncSession = Depends(get_db),
) -> AchievementRead:
    """Mark an achievement as approved."""
    try:
        achievement = await update_achievement(
            db, achievement_id, user_id=DEFAULT_USER_ID, status="approved"
        )
    except ValueError:
        raise HTTPException(status_code=404, detail="Achievement not found")
    return to_read(achievement)


@router.post("/{achievement_id}/hide", response_model=AchievementRead)
async def hide_achievement(
    achievement_id: int,
    db: AsyncSession = Depends(get_db),
) -> AchievementRead:
    """Mark an achievement as hidden."""
    try:
        achievement = await update_achievement(
            db, achievement_id, user_id=DEFAULT_USER_ID, status="hidden"
        )
    except ValueError:
        raise HTTPException(status_code=404, detail="Achievement not found")
    return to_read(achievement)
