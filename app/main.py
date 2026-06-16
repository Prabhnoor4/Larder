import logging

from fastapi import FastAPI

from app.config import settings

logger = logging.getLogger("career_memory")

app = FastAPI(title="Career Memory")


@app.on_event("startup")
async def on_startup() -> None:
    logger.info(
        "Career Memory is starting up — LLM model: %s, embedding model: %s",
        settings.llm_model,
        settings.embedding_model,
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}
