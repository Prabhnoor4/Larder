from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str
    anthropic_api_key: str
    llm_model: str = "claude-sonnet-4-6"
    embedding_model: str = "BAAI/bge-large-en-v1.5"
    app_host: str = "0.0.0.0"
    app_port: int = 8000


settings = Settings()
