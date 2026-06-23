"""Unit tests for the LiteLLM wrapper. The actual API call is always mocked."""

from unittest.mock import AsyncMock, patch

import pytest
from litellm.exceptions import APIConnectionError, RateLimitError

from app.config import settings
from app.services import llm


def _rate_limit_error() -> RateLimitError:
    return RateLimitError("rate limited", "anthropic", "claude-sonnet-4-6")


def _api_connection_error() -> APIConnectionError:
    return APIConnectionError("connection failed", "anthropic", "claude-sonnet-4-6")


@pytest.fixture(autouse=True)
def _no_backoff_sleep():
    """Make tenacity's wait instant so retry tests don't actually sleep."""
    with patch.object(llm._acompletion.retry, "sleep", new=AsyncMock()):
        yield


async def test_complete_uses_defaults_and_returns_response():
    with patch("app.services.llm.litellm.acompletion", new=AsyncMock()) as mock_call, \
            patch("app.services.llm.litellm.token_counter", return_value=42):
        mock_call.return_value = "RESPONSE"

        result = await llm.complete([{"role": "user", "content": "hi"}])

    assert result == "RESPONSE"
    kwargs = mock_call.call_args.kwargs
    assert kwargs["model"] == settings.llm_model
    # No key is forced — LiteLLM resolves the provider key from the environment
    # unless the caller passes one explicitly.
    assert kwargs["api_key"] is None


async def test_complete_respects_explicit_model_and_api_key():
    with patch("app.services.llm.litellm.acompletion", new=AsyncMock()) as mock_call, \
            patch("app.services.llm.litellm.token_counter", return_value=1):
        mock_call.return_value = "ok"

        await llm.complete(
            [{"role": "user", "content": "hi"}],
            model="claude-haiku-4-5",
            api_key="sk-test",
            tools=[{"type": "function", "function": {"name": "f"}}],
        )

    kwargs = mock_call.call_args.kwargs
    assert kwargs["model"] == "claude-haiku-4-5"
    assert kwargs["api_key"] == "sk-test"
    assert kwargs["tools"][0]["function"]["name"] == "f"


async def test_complete_retries_on_rate_limit_then_succeeds():
    call = AsyncMock(side_effect=[_rate_limit_error(), "RECOVERED"])
    with patch("app.services.llm.litellm.acompletion", new=call), \
            patch("app.services.llm.litellm.token_counter", return_value=1):
        result = await llm.complete([{"role": "user", "content": "hi"}])

    assert result == "RECOVERED"
    assert call.call_count == 2


async def test_complete_gives_up_after_five_attempts():
    call = AsyncMock(side_effect=_api_connection_error())
    with patch("app.services.llm.litellm.acompletion", new=call), \
            patch("app.services.llm.litellm.token_counter", return_value=1):
        with pytest.raises(APIConnectionError):
            await llm.complete([{"role": "user", "content": "hi"}])

    assert call.call_count == 5


async def test_complete_does_not_retry_non_retryable_errors():
    call = AsyncMock(side_effect=ValueError("boom"))
    with patch("app.services.llm.litellm.acompletion", new=call), \
            patch("app.services.llm.litellm.token_counter", return_value=1):
        with pytest.raises(ValueError):
            await llm.complete([{"role": "user", "content": "hi"}])

    assert call.call_count == 1


async def test_token_counter_failure_does_not_break_call():
    with patch("app.services.llm.litellm.acompletion", new=AsyncMock()) as mock_call, \
            patch("app.services.llm.litellm.token_counter", side_effect=Exception("nope")):
        mock_call.return_value = "ok"
        result = await llm.complete([{"role": "user", "content": "hi"}])

    assert result == "ok"


async def test_complete_stream_true_returns_async_generator():
    async def fake_stream():
        for chunk in ("a", "b", "c"):
            yield chunk

    with patch("app.services.llm.litellm.acompletion", new=AsyncMock()) as mock_call, \
            patch("app.services.llm.litellm.token_counter", return_value=1):
        mock_call.return_value = fake_stream()

        gen = await llm.complete([{"role": "user", "content": "hi"}], stream=True)
        collected = [chunk async for chunk in gen]

    assert collected == ["a", "b", "c"]
    assert mock_call.call_args.kwargs["stream"] is True


async def test_stream_complete_yields_chunks():
    async def fake_stream():
        for chunk in range(3):
            yield chunk

    with patch("app.services.llm.litellm.acompletion", new=AsyncMock()) as mock_call, \
            patch("app.services.llm.litellm.token_counter", return_value=1):
        mock_call.return_value = fake_stream()

        collected = [
            chunk
            async for chunk in llm.stream_complete([{"role": "user", "content": "hi"}])
        ]

    assert collected == [0, 1, 2]
