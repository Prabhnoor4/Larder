import os
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str

    # The LLM layer is provider-agnostic via LiteLLM. Set `llm_model` to any
    # model string LiteLLM understands and supply the matching provider key
    # below. Examples:
    #   "claude-sonnet-4-6"               -> anthropic_api_key
    #   "gpt-4o"                          -> openai_api_key
    #   "groq/llama-3.3-70b-versatile"    -> groq_api_key
    #   "gemini/gemini-2.0-flash"         -> gemini_api_key
    llm_model: str = "claude-sonnet-4-6"

    # All provider keys are optional — configure only the providers you use.
    anthropic_api_key: Optional[str] = None
    openai_api_key: Optional[str] = None
    groq_api_key: Optional[str] = None
    gemini_api_key: Optional[str] = None

    embedding_model: str = "BAAI/bge-large-en-v1.5"

    # Speech-to-text model, routed through LiteLLM (OpenAI Whisper by default).
    transcription_model: str = "whisper-1"

    # Shared secret for the admin endpoints. If unset, those endpoints are disabled.
    admin_token: Optional[str] = None

    # How often the background scheduler runs ingestion, in minutes.
    ingestion_interval_minutes: int = 15

    app_host: str = "0.0.0.0"
    app_port: int = 8000

    def export_provider_keys(self) -> None:
        """Expose configured provider keys to LiteLLM.

        LiteLLM resolves credentials from the process environment based on the
        model's provider, but pydantic-settings loads `.env` into this object
        rather than into `os.environ`. Bridge the two so a configured key is
        picked up automatically — without overriding a key already set in the
        real environment.
        """
        for env_var, value in {
            "ANTHROPIC_API_KEY": self.anthropic_api_key,
            "OPENAI_API_KEY": self.openai_api_key,
            "GROQ_API_KEY": self.groq_api_key,
            "GEMINI_API_KEY": self.gemini_api_key,
        }.items():
            if value and not os.environ.get(env_var):
                os.environ[env_var] = value


# Settings are populated from the environment / .env, so the required fields
# don't need to be passed explicitly here.
settings = Settings()  # type: ignore[call-arg]
settings.export_provider_keys()
