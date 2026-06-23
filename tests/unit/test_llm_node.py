"""Unit tests for call_llm_with_schema. The LLM call is mocked."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from pydantic import BaseModel

from app.agents.shared.llm_node import LLMSchemaError, call_llm_with_schema


class Sample(BaseModel):
    title: str
    count: int


def _llm_response(tool_arguments) -> SimpleNamespace:
    """Build a fake LiteLLM response carrying one tool call (or none).

    Pass `tool_arguments=None` to simulate the model not calling the tool.
    """
    if tool_arguments is None:
        message = SimpleNamespace(tool_calls=None)
    else:
        function = SimpleNamespace(name="submit_result", arguments=tool_arguments)
        message = SimpleNamespace(tool_calls=[SimpleNamespace(function=function)])
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


def _patch_complete(response):
    return patch(
        "app.agents.shared.llm_node.complete",
        new=AsyncMock(return_value=response),
    )


async def test_returns_parsed_model():
    response = _llm_response('{"title": "Shipped feature", "count": 3}')
    with _patch_complete(response):
        result = await call_llm_with_schema("prompt", "system", Sample)

    assert isinstance(result, Sample)
    assert result.title == "Shipped feature"
    assert result.count == 3


async def test_raises_when_tool_not_called():
    with _patch_complete(_llm_response(None)):
        with pytest.raises(LLMSchemaError, match="did not call"):
            await call_llm_with_schema("prompt", "system", Sample)


async def test_raises_on_invalid_json():
    with _patch_complete(_llm_response("{not valid json")):
        with pytest.raises(LLMSchemaError, match="parse the tool arguments"):
            await call_llm_with_schema("prompt", "system", Sample)


async def test_raises_when_schema_does_not_match():
    # Missing the required "count" field.
    with _patch_complete(_llm_response('{"title": "only title"}')):
        with pytest.raises(LLMSchemaError, match="did not match"):
            await call_llm_with_schema("prompt", "system", Sample)
