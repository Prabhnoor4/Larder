"""Unit tests for the evidence-linking tool (needs the database)."""

from app.models import Achievement, RawEntry
from app.tools.evidence import link_evidence


async def _make_achievement(db_session) -> Achievement:
    """Insert a minimal achievement (with a dummy embedding) for FK purposes."""
    achievement = Achievement(
        user_id=1,
        title="Some achievement",
        narrative="Did something useful.",
        category="technical",
        skills=[],
        embedding=[0.0] * 1024,
    )
    db_session.add(achievement)
    await db_session.flush()
    return achievement


async def test_link_evidence_creates_one_link_per_entry(db_session):
    achievement = await _make_achievement(db_session)

    entry_one = RawEntry(user_id=1, content="evidence one", source="journal")
    entry_two = RawEntry(user_id=1, content="evidence two", source="journal")
    db_session.add_all([entry_one, entry_two])
    await db_session.flush()

    links = await link_evidence(
        db_session,
        achievement_id=achievement.id,
        raw_entry_ids=[entry_one.id, entry_two.id],
        role="supporting",
    )

    assert len(links) == 2
    assert all(link.achievement_id == achievement.id for link in links)
    assert all(link.role == "supporting" for link in links)
    assert {link.raw_entry_id for link in links} == {entry_one.id, entry_two.id}


async def test_link_evidence_defaults_to_primary_role(db_session):
    achievement = await _make_achievement(db_session)
    entry = RawEntry(user_id=1, content="evidence", source="journal")
    db_session.add(entry)
    await db_session.flush()

    links = await link_evidence(
        db_session, achievement_id=achievement.id, raw_entry_ids=[entry.id]
    )

    assert len(links) == 1
    assert links[0].role == "primary"
