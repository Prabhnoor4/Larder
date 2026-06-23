"""Unit tests for EmbeddingService. The sentence-transformers model is mocked."""

from unittest.mock import MagicMock, patch

import numpy as np

from app.services.embeddings import EmbeddingService


def _fake_model(vectors):
    model = MagicMock()
    model.encode.return_value = np.array(vectors)
    return model


async def test_embed_returns_one_vector_per_text():
    fake = _fake_model([[0.1, 0.2], [0.3, 0.4]])
    with patch(
        "app.services.embeddings.SentenceTransformer", return_value=fake
    ):
        service = EmbeddingService(model_name="fake-model")
        result = await service.embed(["a", "b"])

    assert result == [[0.1, 0.2], [0.3, 0.4]]
    assert all(isinstance(v, list) for v in result)


async def test_embed_one_returns_single_vector():
    fake = _fake_model([[1.0, 2.0, 3.0]])
    with patch(
        "app.services.embeddings.SentenceTransformer", return_value=fake
    ):
        service = EmbeddingService(model_name="fake-model")
        result = await service.embed_one("hello")

    assert result == [1.0, 2.0, 3.0]


async def test_embed_empty_list_skips_model():
    with patch(
        "app.services.embeddings.SentenceTransformer"
    ) as mock_st:
        service = EmbeddingService(model_name="fake-model")
        result = await service.embed([])

    assert result == []
    mock_st.assert_not_called()


async def test_model_is_lazily_loaded_once():
    with patch(
        "app.services.embeddings.SentenceTransformer",
        return_value=_fake_model([[0.0]]),
    ) as mock_st:
        service = EmbeddingService(model_name="fake-model")
        # Not loaded just by constructing.
        mock_st.assert_not_called()

        await service.embed_one("x")
        await service.embed_one("y")

    # Loaded exactly once and cached across calls.
    mock_st.assert_called_once_with("fake-model")


def test_normalize_and_numpy_flags_passed_to_encode():
    fake = _fake_model([[0.1, 0.2]])
    with patch(
        "app.services.embeddings.SentenceTransformer", return_value=fake
    ):
        service = EmbeddingService(model_name="fake-model")
        service._embed_sync(["a"])

    kwargs = fake.encode.call_args.kwargs
    assert kwargs["normalize_embeddings"] is True
    assert kwargs["convert_to_numpy"] is True
