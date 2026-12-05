"""Application settings, read from environment variables (and a local .env file in development).

Nothing secret has a default: if DATABASE_URL is missing the app refuses to start,
which is better than silently connecting to the wrong database.
"""

from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Looked up relative to the working directory: backend/ (../.env) or the repo root (.env).
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["local", "test", "production"] = "local"
    # The API's runtime role: owns no tables, so row-level security applies (MVP ADR-003).
    database_url: str = Field(description="postgresql+asyncpg://user:password@host:port/db")
    # The owner role used by Alembic. Falls back to database_url for single-role setups.
    migration_database_url: str | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    sql_echo: bool = False
    health_db_timeout_seconds: float = 2.0
    # Load the bundled knowledge articles into the database at startup (idempotent, cheap when
    # nothing changed). Turn off only where the database is read-only.
    knowledge_sync_on_startup: bool = True

    # Sessions: an opaque token in an httpOnly cookie, stored hashed in app_sessions.
    session_cookie_name: str = "forge_session"
    session_ttl_hours: int = Field(default=24 * 14, ge=1)
    # Secure cookies are only sent over HTTPS. Turn off only for plain-http local development.
    session_cookie_secure: bool = True
    # Sign-ups allowed per client IP per hour. Raise only for automated end-to-end runs.
    register_limit_per_hour: int = Field(default=10, ge=1, le=1000)

    # Bring-your-own-key model providers (ADR 0021). Keys are encrypted with this AES-256 key:
    # urlsafe base64 of 32 random bytes; comma-separate several, newest first, to rotate.
    # Without it, connections that need no key (Ollama) still work; keys can't be saved.
    provider_keys_encryption_key: SecretStr | None = None
    # Allow provider addresses on private networks or this machine (Ollama, LM Studio).
    # Unset: allowed when ENVIRONMENT=local, refused otherwise.
    allow_private_provider_urls: bool | None = None

    @field_validator("database_url", "migration_database_url")
    @classmethod
    def _require_asyncpg(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use the postgresql+asyncpg:// driver")
        return value

    @property
    def private_provider_urls_allowed(self) -> bool:
        if self.allow_private_provider_urls is not None:
            return self.allow_private_provider_urls
        return self.environment == "local"

    @property
    def effective_migration_url(self) -> str:
        return self.migration_database_url or self.database_url


@lru_cache
def get_settings() -> Settings:
    """Settings are read once per process."""
    return Settings()  # type: ignore[call-arg]  # values come from the environment
