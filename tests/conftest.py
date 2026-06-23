"""Shared pytest fixtures, including a real-Postgres test database.

The ORM models use Postgres-only types (ARRAY, JSONB, pgvector, TSVECTOR), so
tests that touch the database need a real Postgres with the `vector` extension.
If it isn't reachable, the db-backed tests skip instead of failing — start it
with `make up` to run them.
"""

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import settings
from app.models import Base


@pytest_asyncio.fixture
async def db_engine():
    """Create all tables in the test database, then drop them afterwards."""
    engine = create_async_engine(settings.database_url)

    # Skip db-backed tests cleanly if Postgres isn't running.
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        await engine.dispose()
        pytest.skip("Postgres not reachable — run `make up` to start the test DB")

    async with engine.begin() as conn:
        # pgvector is required for the achievements.embedding column.
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine):
    """Provide a database session bound to the test database."""
    TestSession = async_sessionmaker(bind=db_engine, expire_on_commit=False)
    async with TestSession() as session:
        yield session
        await session.rollback()
