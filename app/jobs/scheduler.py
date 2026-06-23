"""Background scheduler that runs ingestion on a fixed interval.

Uses APScheduler's AsyncIOScheduler so the job runs on the app's event loop.
The cadence is controlled by the INGESTION_INTERVAL_MINUTES setting.
"""

import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.agents.ingestion.graph import run_ingestion_for_user
from app.config import settings
from app.db import AsyncSessionLocal

logger = logging.getLogger("career_memory.scheduler")

# user_id is hardcoded for now; multi-user support comes later.
DEFAULT_USER_ID = 1

# Stable job id so we never register the ingestion job twice.
INGESTION_JOB_ID = "run_ingestion"

scheduler = AsyncIOScheduler()


async def run_scheduled_ingestion() -> None:
    """Run ingestion for the default user. Never raises — failures are logged."""
    logger.info("Scheduled ingestion run starting")
    try:
        async with AsyncSessionLocal() as db:
            summary = await run_ingestion_for_user(db, user_id=DEFAULT_USER_ID)
            await db.commit()
        logger.info("Scheduled ingestion finished: %s", summary)
    except Exception:
        # The scheduler should keep running even if one run fails.
        logger.exception("Scheduled ingestion run failed")


def start_scheduler() -> None:
    """Register the ingestion job and start the scheduler (idempotent)."""
    if scheduler.running:
        return

    scheduler.add_job(
        run_scheduled_ingestion,
        trigger=IntervalTrigger(minutes=settings.ingestion_interval_minutes),
        id=INGESTION_JOB_ID,
        replace_existing=True,
    )
    scheduler.start()
    logger.info(
        "Scheduler started; ingestion will run every %d minute(s)",
        settings.ingestion_interval_minutes,
    )


def stop_scheduler() -> None:
    """Shut the scheduler down if it's running."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")
