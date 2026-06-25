"""Convert audio recordings to text using a speech-to-text model.

Transcription is routed through LiteLLM, which supports OpenAI's Whisper API.
Whisper is an OpenAI model, so it uses the OpenAI key; LiteLLM resolves it from
the environment (bridged from settings in app/config.py) or we pass it explicitly.
"""

import litellm

from app.config import settings

# Audio formats Whisper accepts that we explicitly support.
SUPPORTED_AUDIO_FORMATS = {"m4a", "mp3", "wav", "webm", "ogg"}


class TranscriptionService:
    """Wraps the Whisper transcription call behind a simple async method."""

    async def transcribe(self, audio_path: str, language: str = "en") -> str:
        """Transcribe an audio file to text.

        Args:
            audio_path: Path to the audio file on disk. Its extension is used
                by Whisper to detect the format, so it must be one of the
                supported formats (m4a, mp3, wav, webm, ogg).
            language: ISO language code hint to improve accuracy.

        Returns:
            The transcribed text.

        Raises:
            RuntimeError: If transcription fails.
        """
        try:
            # Open in binary mode; LiteLLM/OpenAI read the file and its name.
            with open(audio_path, "rb") as audio_file:
                response = await litellm.atranscription(
                    model=settings.transcription_model,
                    file=audio_file,
                    api_key=settings.openai_api_key,
                    language=language,
                )
        except Exception as error:
            raise RuntimeError(f"Audio transcription failed: {error}") from error

        return str(response.text)


# Module-level singleton — the service is stateless and cheap to share.
transcription_service = TranscriptionService()
