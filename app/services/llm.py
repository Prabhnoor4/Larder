"""Thin async wrapper around LiteLLM for chat completion calls.

The rest of the app talks to the LLM through `complete` / `stream_complete` so
that retry, logging, and default-resolution live in one place. Token counts are
estimated with `litellm.token_counter` (the LiteLLM-native, provider-aware
counter) rather than a generic tokenizer.
"""

import logging
import time
from typing import Any, AsyncGenerator, Optional

import litellm
from litellm.exceptions import APIConnectionError, RateLimitError
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.config import settings

logger = logging.getLogger("career_memory.llm")

Message = dict[str, Any]

# Transient failures worth retrying; everything else (bad request, auth) is fatal.
_RETRYABLE_EXCEPTIONS = (RateLimitError, APIConnectionError)

# Exponential backoff: ~2s, 4s, 8s, 16s (capped at 30s), up to 5 attempts.
_retryable = retry(
    retry=retry_if_exception_type(_RETRYABLE_EXCEPTIONS),
    wait=wait_exponential(multiplier=1, min=2, max=30),
    stop=stop_after_attempt(5),
    reraise=True,
)


def _estimate_input_tokens(model: str, messages: list[Message]) -> Optional[int]:
    """Best-effort input token estimate; never let counting fail a real call."""
    try:
        return int(litellm.token_counter(model=model, messages=messages))
    except Exception:  # noqa: BLE001 - counting is advisory only
        return None


@_retryable
async def _acompletion(**kwargs: Any) -> Any:
    return await litellm.acompletion(**kwargs)


async def complete(
    messages: list[Message],
    model: Optional[str] = None,
    tools: Optional[list[dict[str, Any]]] = None,
    api_key: Optional[str] = None,
    stream: bool = False,
    **kwargs: Any,
) -> Any:
    """Make a chat completion call.

    Returns the LiteLLM response object, or — when `stream=True` — the async
    generator produced by `stream_complete`.
    """
    model = model or settings.llm_model

    if stream:
        return stream_complete(
            messages,
            model=model,
            tools=tools,
            api_key=api_key,
            **kwargs,
        )

    estimated_tokens = _estimate_input_tokens(model, messages)
    start = time.perf_counter()
    response = await _acompletion(
        model=model,
        messages=messages,
        tools=tools,
        api_key=api_key,
        **kwargs,
    )
    duration = time.perf_counter() - start
    logger.info(
        "llm.complete model=%s messages=%d est_input_tokens=%s duration=%.3fs",
        model,
        len(messages),
        estimated_tokens,
        duration,
    )
    return response


async def stream_complete(
    messages: list[Message],
    model: Optional[str] = None,
    tools: Optional[list[dict[str, Any]]] = None,
    api_key: Optional[str] = None,
    **kwargs: Any,
) -> AsyncGenerator[Any, None]:
    """Yield streaming completion chunks as they arrive from LiteLLM."""
    model = model or settings.llm_model

    estimated_tokens = _estimate_input_tokens(model, messages)
    start = time.perf_counter()
    # The retry wraps establishing the stream; once chunks flow we don't retry.
    response = await _acompletion(
        model=model,
        messages=messages,
        tools=tools,
        api_key=api_key,
        stream=True,
        **kwargs,
    )

    chunks = 0
    async for chunk in response:
        chunks += 1
        yield chunk

    duration = time.perf_counter() - start
    logger.info(
        "llm.stream_complete model=%s messages=%d est_input_tokens=%s "
        "chunks=%d duration=%.3fs",
        model,
        len(messages),
        estimated_tokens,
        chunks,
        duration,
    )
