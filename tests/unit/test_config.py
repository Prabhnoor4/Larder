"""Unit tests for provider-key bridging in Settings."""

import os

from app.config import Settings


def _settings(**overrides) -> Settings:
    base = {"database_url": "postgresql+asyncpg://u:p@localhost/db"}
    base.update(overrides)
    # _env_file=None so the real .env doesn't leak into these cases.
    return Settings(_env_file=None, **base)


def test_export_sets_configured_keys(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    settings = _settings(groq_api_key="gk-123", openai_api_key="ok-456")
    settings.export_provider_keys()

    assert os.environ["GROQ_API_KEY"] == "gk-123"
    assert os.environ["OPENAI_API_KEY"] == "ok-456"


def test_export_skips_unset_keys(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)

    _settings(anthropic_api_key="ak-1").export_provider_keys()

    assert "GEMINI_API_KEY" not in os.environ


def test_export_does_not_override_existing_env(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "real-env-key")

    _settings(openai_api_key="from-dotenv").export_provider_keys()

    # A key already present in the real environment wins.
    assert os.environ["OPENAI_API_KEY"] == "real-env-key"


def test_provider_keys_are_optional(monkeypatch):
    # Clear any keys present in the process environment (pydantic reads os.environ).
    for var in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(var, raising=False)

    # Constructing with no provider key at all must not raise.
    settings = _settings()
    assert settings.anthropic_api_key is None
    assert settings.openai_api_key is None
