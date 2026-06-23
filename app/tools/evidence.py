"""Database tool for linking achievements to their supporting evidence."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import EvidenceLink


async def link_evidence(
    db: AsyncSession,
    achievement_id: int,
    raw_entry_ids: list[int],
    role: str = "primary",
) -> list[EvidenceLink]:
    """Link an achievement to the raw entries that back it up.

    Args:
        db: Database session.
        achievement_id: The achievement to attach evidence to.
        raw_entry_ids: The raw entries that serve as evidence.
        role: How the evidence relates ('primary', 'supporting', or 'context').

    Returns:
        The created EvidenceLink rows.
    """
    links = [
        EvidenceLink(
            achievement_id=achievement_id,
            raw_entry_id=raw_entry_id,
            role=role,
        )
        for raw_entry_id in raw_entry_ids
    ]
    db.add_all(links)
    await db.flush()
    return links
