"""Unit tests for the entry tools.

The clustering tests are pure (no database) and always run. The query tests use
the shared db_session fixture and skip when Postgres isn't available.
"""

from datetime import datetime

from app.models import RawEntry
from app.tools.entries import (
    cluster_by_temporal_and_tags,
    get_entry,
    list_unprocessed_entries,
    mark_processed,
)


def _entry(entry_id, day, tags, source="journal", metadata=None) -> RawEntry:
    """Build an in-memory RawEntry for clustering tests (no DB needed)."""
    return RawEntry(
        id=entry_id,
        content=f"entry {entry_id}",
        created_at=datetime(2026, 1, day),
        tags=tags,
        source=source,
        metadata_=metadata,
    )


# --- Pure clustering tests --------------------------------------------------


async def test_clusters_entries_within_window_sharing_a_tag():
    entries = [
        _entry(1, day=1, tags=["python"]),
        _entry(2, day=5, tags=["python", "api"]),  # 4 days later, shares "python"
    ]
    clusters = await cluster_by_temporal_and_tags(entries)
    assert len(clusters) == 1
    assert {e.id for e in clusters[0]} == {1, 2}


async def test_separates_entries_outside_time_window():
    entries = [
        _entry(1, day=1, tags=["python"]),
        _entry(2, day=20, tags=["python"]),  # 19 days later — too far apart
    ]
    clusters = await cluster_by_temporal_and_tags(entries)
    assert len(clusters) == 2


async def test_separates_entries_without_a_shared_tag():
    entries = [
        _entry(1, day=1, tags=["python"]),
        _entry(2, day=3, tags=["design"]),  # close in time but no shared tag
    ]
    clusters = await cluster_by_temporal_and_tags(entries)
    assert len(clusters) == 2


async def test_clustering_is_transitive():
    # 1<->2 share "python"; 2<->3 share "api". 1 and 3 connect through 2,
    # even though 1 and 3 don't directly share a tag.
    entries = [
        _entry(1, day=1, tags=["python"]),
        _entry(2, day=5, tags=["python", "api"]),
        _entry(3, day=9, tags=["api"]),
    ]
    clusters = await cluster_by_temporal_and_tags(entries)
    assert len(clusters) == 1
    assert {e.id for e in clusters[0]} == {1, 2, 3}


async def test_project_uploads_each_form_their_own_cluster():
    entries = [
        _entry(1, day=1, tags=[], source="project_upload"),
        _entry(2, day=2, tags=[], source="project_upload"),
    ]
    clusters = await cluster_by_temporal_and_tags(entries)
    assert len(clusters) == 2


# --- DB-backed query tests --------------------------------------------------


async def test_list_unprocessed_then_mark_processed(db_session):
    first = RawEntry(user_id=1, content="one", source="journal")
    second = RawEntry(user_id=1, content="two", source="journal")
    db_session.add_all([first, second])
    await db_session.flush()

    unprocessed = await list_unprocessed_entries(db_session, user_id=1)
    assert {e.id for e in unprocessed} == {first.id, second.id}

    await mark_processed(db_session, [first.id], user_id=1)

    still_unprocessed = await list_unprocessed_entries(db_session, user_id=1)
    assert [e.id for e in still_unprocessed] == [second.id]


async def test_get_entry_is_scoped_by_user(db_session):
    entry = RawEntry(user_id=1, content="mine", source="journal")
    db_session.add(entry)
    await db_session.flush()

    assert (await get_entry(db_session, entry.id, user_id=1)).content == "mine"
    # Wrong user shouldn't see it.
    assert await get_entry(db_session, entry.id, user_id=2) is None
    # Missing id returns None.
    assert await get_entry(db_session, 999999, user_id=1) is None
