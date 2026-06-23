"""Manually run ingestion from the command line.

Useful for testing the ingestion pipeline without waiting for the scheduler.

Run from the project root with:
    python -m scripts.run_ingestion_manually
"""

import asyncio
import json

from app.agents.ingestion.graph import run_ingestion_for_user
from app.db import AsyncSessionLocal

# user_id is hardcoded for now; multi-user support comes later.
DEFAULT_USER_ID = 1


async def main() -> None:
    """Run ingestion for the default user and print the summary."""
    async with AsyncSessionLocal() as db:
        summary = await run_ingestion_for_user(db, user_id=DEFAULT_USER_ID)
        await db.commit()

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
