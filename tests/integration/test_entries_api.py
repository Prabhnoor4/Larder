"""Integration tests for the /entries API.

These talk to a real Postgres (the models use Postgres-only column types like
ARRAY and JSONB, so SQLite can't stand in). If the database isn't reachable
the tests skip instead of failing — start it with `make up` to run them.
"""

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings
from app.db import get_db
from app.main import app
from app.models import RawEntry

ENTRIES_URL = "/api/v1/entries/"


@pytest_asyncio.fixture
async def db_engine():
    engine = create_async_engine(settings.database_url)

    # Skip the whole module if Postgres isn't up rather than erroring out.
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        await engine.dispose()
        pytest.skip("Postgres not reachable — run `make up` to start the test DB")

    # Create just the raw_entries table; we don't need the rest of the schema.
    async with engine.begin() as conn:
        await conn.run_sync(RawEntry.__table__.create, checkfirst=True)

    yield engine

    async with engine.begin() as conn:
        await conn.run_sync(RawEntry.__table__.drop, checkfirst=True)
    await engine.dispose()


@pytest_asyncio.fixture
async def client(db_engine):
    """An HTTP client wired to the test database with a clean table."""
    TestSession = async_sessionmaker(bind=db_engine, expire_on_commit=False)

    async def override_get_db():
        async with TestSession() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db

    # Start each test from an empty table.
    async with db_engine.begin() as conn:
        await conn.execute(text("DELETE FROM raw_entries"))

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


async def _mark_processed(db_engine, entry_id: int) -> None:
    """Set processed_at on an entry directly, to simulate processing."""
    async with db_engine.begin() as conn:
        await conn.execute(
            text("UPDATE raw_entries SET processed_at = now() WHERE id = :id"),
            {"id": entry_id},
        )


async def test_create_entry(client):
    response = await client.post(
        ENTRIES_URL,
        json={
            "content": "Shipped the new login flow",
            "tags": ["work", "auth"],
            "metadata": {"mood": "good"},
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["id"] > 0
    assert body["content"] == "Shipped the new login flow"
    assert body["tags"] == ["work", "auth"]
    assert body["source"] == "journal"
    assert body["metadata"] == {"mood": "good"}
    assert body["processed_at"] is None
    assert body["created_at"] is not None


async def test_create_entry_rejects_empty_content(client):
    response = await client.post(ENTRIES_URL, json={"content": ""})
    assert response.status_code == 422


async def test_read_entry(client):
    created = await client.post(ENTRIES_URL, json={"content": "first note"})
    entry_id = created.json()["id"]

    response = await client.get(f"/api/v1/entries/{entry_id}")

    assert response.status_code == 200
    assert response.json()["content"] == "first note"


async def test_read_missing_entry_returns_404(client):
    response = await client.get("/api/v1/entries/999999")
    assert response.status_code == 404


async def test_list_with_pagination(client):
    for i in range(3):
        await client.post(ENTRIES_URL, json={"content": f"entry {i}"})

    response = await client.get(ENTRIES_URL, params={"skip": 0, "limit": 2})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3      # total ignores pagination
    assert len(body["items"]) == 2  # but only `limit` items returned

    # Second page has the remaining entry.
    page_two = await client.get(ENTRIES_URL, params={"skip": 2, "limit": 2})
    assert len(page_two.json()["items"]) == 1


async def test_filter_by_processed(client, db_engine):
    a = await client.post(ENTRIES_URL, json={"content": "processed one"})
    await client.post(ENTRIES_URL, json={"content": "unprocessed one"})
    await _mark_processed(db_engine, a.json()["id"])

    processed = await client.get(ENTRIES_URL, params={"processed": True})
    assert processed.json()["total"] == 1
    assert processed.json()["items"][0]["content"] == "processed one"

    unprocessed = await client.get(ENTRIES_URL, params={"processed": False})
    assert unprocessed.json()["total"] == 1
    assert unprocessed.json()["items"][0]["content"] == "unprocessed one"

    # No filter returns both.
    everything = await client.get(ENTRIES_URL)
    assert everything.json()["total"] == 2
