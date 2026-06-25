"""Helper for getting structured output from the LLM via tool calling.

Instead of asking the model for JSON and hoping it parses, we expose a single
`submit_result` tool whose parameters are the Pydantic schema we want back, then
read the model's tool call and validate it into that schema.
"""

import json
from typing import Optional, TypeVar

from pydantic import BaseModel, ValidationError

from app.services.llm import complete

# The single tool we force the model to call to return its answer.
SUBMIT_TOOL_NAME = "submit_result"

# Lets callers get back the exact schema type they passed in.
SchemaT = TypeVar("SchemaT", bound=BaseModel)


class LLMSchemaError(Exception):
    """Raised when the LLM doesn't return a valid structured result."""


async def call_llm_with_schema(
    prompt: str,
    system: str,
    output_schema: type[SchemaT],
    model: Optional[str] = None,
) -> SchemaT:
    """Call the LLM and return its answer parsed into a Pydantic model.

    A single `submit_result` tool is built from `output_schema`, and the model
    is forced to call it. The tool's arguments are then validated into the schema.

    Args:
        prompt: The user prompt (the task input).
        system: The system prompt describing the task.
        output_schema: The Pydantic model the result must match.
        model: Optional model override; defaults to the configured model.

    Returns:
        An instance of `output_schema`.

    Raises:
        LLMSchemaError: If the model doesn't call the tool, or its arguments
            can't be parsed/validated into the schema.
    """
    # Describe the result we want as a tool, using the schema's JSON Schema.
    submit_tool = {
        "type": "function",
        "function": {
            "name": SUBMIT_TOOL_NAME,
            "description": "Submit the final structured result. You must call this tool.",
            "parameters": output_schema.model_json_schema(),
        },
    }
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": prompt},
    ]

    response = await complete(
        messages=messages,
        model=model,
        tools=[submit_tool],
        # Force the model to answer by calling our tool.
        tool_choice={"type": "function", "function": {"name": SUBMIT_TOOL_NAME}},
    )

    tool_calls = response.choices[0].message.tool_calls
    if not tool_calls:
        raise LLMSchemaError(
            f"The model did not call the '{SUBMIT_TOOL_NAME}' tool."
        )

    # Tool arguments arrive as a JSON string.
    raw_arguments = tool_calls[0].function.arguments
    try:
        arguments = json.loads(raw_arguments)
    except json.JSONDecodeError as error:
        raise LLMSchemaError(
            f"Could not parse the tool arguments as JSON: {error}"
        ) from error

    try:
        return output_schema.model_validate(arguments)
    except ValidationError as error:
        raise LLMSchemaError(
            f"Tool arguments did not match {output_schema.__name__}: {error}"
        ) from error
