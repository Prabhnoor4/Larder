"""Unit tests for TranscriptionService. The Whisper API call is mocked."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from app.services.transcription import TranscriptionService


async def test_transcribe_returns_text(tmp_path):
    audio_path = tmp_path / "note.m4a"
    audio_path.write_bytes(b"fake audio bytes")

    # LiteLLM returns an object with a `.text` attribute.
    fake_response = SimpleNamespace(text="hello world")
    with patch(
        "app.services.transcription.litellm.atranscription",
        new=AsyncMock(return_value=fake_response),
    ) as mock_call:
        service = TranscriptionService()
        result = await service.transcribe(str(audio_path), language="en")

    assert result == "hello world"
    assert mock_call.call_args.kwargs["language"] == "en"


async def test_transcribe_wraps_errors(tmp_path):
    audio_path = tmp_path / "note.mp3"
    audio_path.write_bytes(b"fake audio bytes")

    with patch(
        "app.services.transcription.litellm.atranscription",
        new=AsyncMock(side_effect=Exception("api down")),
    ):
        service = TranscriptionService()
        with pytest.raises(RuntimeError, match="Audio transcription failed"):
            await service.transcribe(str(audio_path))
