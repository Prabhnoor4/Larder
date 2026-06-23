from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import RawEntry
from app.schemas.entry import EntryCreate, EntryList, EntryRead

# user_id is hardcoded for now; multi-user support comes later.
DEFAULT_USER_ID = 1

router = APIRouter(prefix="/entries", tags=["entries"])


def to_read(entry: RawEntry) -> EntryRead:
    """Convert a RawEntry row into its API response shape.

    Done explicitly because the model stores the JSON column as `metadata_`
    (the attribute `metadata` is reserved by SQLAlchemy), while the API
    exposes it as `metadata`.
    """
    return EntryRead(
        id=entry.id,
        content=entry.content,
        tags=entry.tags,
        source=entry.source,
        metadata=entry.metadata_,
        processed_at=entry.processed_at,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


@router.post("/", response_model=EntryRead, status_code=201)
async def create_entry(
    payload: EntryCreate,
    db: AsyncSession = Depends(get_db),
) -> EntryRead:
    entry = RawEntry(
        user_id=DEFAULT_USER_ID,
        content=payload.content,
        tags=payload.tags,
        source=payload.source,
        metadata_=payload.metadata,
    )
    db.add(entry)
    # flush to get the generated id, then refresh to load the DB-set timestamps.
    await db.flush()
    await db.refresh(entry)
    return to_read(entry)


@router.get("/", response_model=EntryList)
async def list_entries(
    db: AsyncSession = Depends(get_db),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    processed: Optional[bool] = None,
) -> EntryList:
    # Optional filter: processed entries have a processed_at timestamp set.
    filter_clause = None
    if processed is True:
        filter_clause = RawEntry.processed_at.is_not(None)
    elif processed is False:
        filter_clause = RawEntry.processed_at.is_(None)

    count_query = select(func.count()).select_from(RawEntry)
    list_query = (
        select(RawEntry)
        .order_by(RawEntry.created_at.desc())
        .offset(skip)
        .limit(limit)
    )
    if filter_clause is not None:
        count_query = count_query.where(filter_clause)
        list_query = list_query.where(filter_clause)

    total = await db.scalar(count_query)
    result = await db.execute(list_query)
    entries = result.scalars().all()

    return EntryList(
        items=[to_read(entry) for entry in entries],
        total=total or 0,
    )


@router.get("/{entry_id}", response_model=EntryRead)
async def get_entry(
    entry_id: int,
    db: AsyncSession = Depends(get_db),
) -> EntryRead:
    entry = await db.get(RawEntry, entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Entry not found")
    return to_read(entry)
