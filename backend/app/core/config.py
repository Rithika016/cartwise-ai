from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "CartWise AI"
    environment: str = "development"
    log_level: str = "INFO"

    secret_key: str = Field(
        default="dev-only-insecure-secret-key-change-in-production-32bytes",
        min_length=16,
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 120

    database_url: str = "sqlite:///./cartwise_dev.db"

    gemini_api_key: str = ""
    gemini_chat_model: str = "gemini-2.5-flash"
    gemini_embed_model: str = "text-embedding-004"
    embedding_dim: int = 768
    llm_timeout_seconds: float = 20.0
    llm_max_retries: int = 2

    rate_limit_requests_per_minute: int = 120
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")


@lru_cache
def get_settings() -> Settings:
    return Settings()
