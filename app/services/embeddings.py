"""Sentence-transformers embedding service.

The model is loaded lazily on first use (it's heavy and not needed for every
process) and embedding runs in a worker thread since sentence-transformers is
synchronous and CPU-bound.
"""

import asyncio
from typing import Optional

from sentence_transformers import SentenceTransformer

from app.config import settings


class EmbeddingService:
    def __init__(self, model_name: Optional[str] = None) -> None:
        self._model_name = model_name or settings.embedding_model
        self._model: Optional[SentenceTransformer] = None

    @property
    def model(self) -> SentenceTransformer:
        if self._model is None:
            self._model = SentenceTransformer(self._model_name)
        return self._model

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        # normalize so vectors are unit-length for cosine similarity search.
        vectors = self.model.encode(
            texts,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        return [vector.tolist() for vector in vectors]

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts, returning one vector per input."""
        if not texts:
            return []
        return await asyncio.to_thread(self._embed_sync, texts)

    async def embed_one(self, text: str) -> list[float]:
        """Embed a single text and return its vector."""
        vectors = await self.embed([text])
        return vectors[0]


# Module-level singleton — share one loaded model across the app.
embedding_service = EmbeddingService()
