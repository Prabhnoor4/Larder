import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.achievements import router as achievements_router
from app.api.admin import router as admin_router
from app.api.entries import router as entries_router
from app.api.projects import router as projects_router
from app.api.voice import router as voice_router
from app.config import settings
from app.jobs.scheduler import start_scheduler, stop_scheduler

logger = logging.getLogger("career_memory")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Start the background scheduler on startup, stop it on shutdown."""
    logger.info(
        "Career Memory is starting up — LLM model: %s, embedding model: %s",
        settings.llm_model,
        settings.embedding_model,
    )
    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(title="Career Memory", lifespan=lifespan)

app.include_router(entries_router, prefix="/api/v1")
app.include_router(projects_router, prefix="/api/v1")
app.include_router(voice_router, prefix="/api/v1")
app.include_router(admin_router, prefix="/api/v1")
app.include_router(achievements_router, prefix="/api/v1")


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
