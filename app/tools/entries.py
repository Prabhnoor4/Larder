"""Database tools for working with raw entries.

These are plain async functions the agent layer will call. They contain no agent
or LLM logic — just focused database operations and one deterministic clustering
helper.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import RawEntry

# Entries within this window can be clustered together (if they share a tag).
CLUSTER_TIME_WINDOW = timedelta(days=14)


async def list_unprocessed_entries(
    db: AsyncSession, user_id: int = 1, limit: int = 50
) -> list[RawEntry]:
    """List a user's entries that haven't been processed yet (oldest first)."""
    query = (
        select(RawEntry)
        .where(RawEntry.user_id == user_id, RawEntry.processed_at.is_(None))
        .order_by(RawEntry.created_at.asc())
        .limit(limit)
    )
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_entry(
    db: AsyncSession, entry_id: int, user_id: int = 1
) -> RawEntry | None:
    """Fetch a single entry by ID, scoped to the given user."""
    query = select(RawEntry).where(
        RawEntry.id == entry_id, RawEntry.user_id == user_id
    )
    result = await db.execute(query)
    return result.scalar_one_or_none()


async def mark_processed(
    db: AsyncSession, entry_ids: list[int], user_id: int = 1
) -> None:
    """Mark the given entries as processed by stamping processed_at."""
    if not entry_ids:
        return

    statement = (
        update(RawEntry)
        .where(RawEntry.id.in_(entry_ids), RawEntry.user_id == user_id)
        .values(processed_at=datetime.now(timezone.utc))
    )
    await db.execute(statement)
    await db.flush()


def _sort_entries(entries: list[RawEntry]) -> list[RawEntry]:
    """Sort entries by creation time, then id, for stable output."""
    return sorted(entries, key=lambda entry: (entry.created_at, entry.id))


def _cluster_project_uploads(entries: list[RawEntry]) -> list[list[RawEntry]]:
    """Group project-upload entries that belong to the same upload.

    Entries are grouped by a `project_upload_id` in their metadata when present;
    otherwise each project entry stands on its own.
    """
    groups: dict[object, list[RawEntry]] = {}
    for entry in entries:
        metadata = entry.metadata_ or {}
        group_key = metadata.get("project_upload_id", f"entry-{entry.id}")
        groups.setdefault(group_key, []).append(entry)
    return list(groups.values())


def _cluster_by_time_and_tags(entries: list[RawEntry]) -> list[list[RawEntry]]:
    """Group entries that are within the time window AND share a tag.

    Uses a simple union-find: two entries are connected if they qualify, and
    each connected group becomes one cluster.
    """
    # Each entry starts as its own group, identified by its index.
    parent = list(range(len(entries)))

    def find_root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]  # path compression
            index = parent[index]
        return index

    def union(first: int, second: int) -> None:
        parent[find_root(first)] = find_root(second)

    # Connect every qualifying pair of entries.
    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            first_entry = entries[i]
            second_entry = entries[j]
            close_in_time = (
                abs(first_entry.created_at - second_entry.created_at)
                <= CLUSTER_TIME_WINDOW
            )
            shares_a_tag = bool(set(first_entry.tags or []) & set(second_entry.tags or []))
            if close_in_time and shares_a_tag:
                union(i, j)

    # Collect entries that share a root into the same cluster.
    clusters_by_root: dict[int, list[RawEntry]] = {}
    for index, entry in enumerate(entries):
        clusters_by_root.setdefault(find_root(index), []).append(entry)
    return list(clusters_by_root.values())


async def cluster_by_temporal_and_tags(
    entries: list[RawEntry],
) -> list[list[RawEntry]]:
    """Group entries into preliminary clusters before the LLM refines them.

    Two rules, applied deterministically:
      - All entries from a single project upload are grouped together.
      - Other entries are grouped when they fall within 14 days of each other
        AND share at least one tag.

    Args:
        entries: The entries to cluster.

    Returns:
        A list of clusters, each a list of entries. Clusters and the entries
        inside them are sorted by creation time for stable, repeatable output.
    """
    project_entries = [e for e in entries if e.source == "project_upload"]
    other_entries = [e for e in entries if e.source != "project_upload"]

    clusters = _cluster_project_uploads(project_entries)
    clusters.extend(_cluster_by_time_and_tags(other_entries))

    # Sort entries inside each cluster, then sort the clusters themselves.
    sorted_clusters = [_sort_entries(cluster) for cluster in clusters]
    sorted_clusters.sort(key=lambda cluster: (cluster[0].created_at, cluster[0].id))
    return sorted_clusters
