"""Application settings, read from environment variables (and a local .env file in development).

Nothing secret has a default: if DATABASE_URL is missing the app refuses to start,
which is better than silently connecting to the wrong database.
"""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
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
    # Execute queued agent runs in a background task of this process (ADR 0032). Tests turn it
    # off and drive the worker step by step.
    run_worker_enabled: bool = True

    # Sessions: an opaque token in an httpOnly cookie, stored hashed in app_sessions.
    session_cookie_name: str = "forge_session"
    session_ttl_hours: int = Field(default=24 * 14, ge=1)
    # Secure cookies are only sent over HTTPS. Turn off only for plain-http local development.
    session_cookie_secure: bool = True
    # Sign-ups allowed per client IP per hour. Raise only for automated end-to-end runs.
    register_limit_per_hour: int = Field(default=10, ge=1, le=1000)

    # Email and password sign-in. Turn off for a hosted install that signs in with Google only;
    # keep on for self-hosted, offline and demo installs (ADR 0030).
    password_auth_enabled: bool = True

    # Sign in with Google (OpenID Connect, ADR 0030). Enabled only when all three are set.
    # Create the OAuth client in Google Cloud Console (docs/DEPLOYMENT_GUIDE.md).
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    # The address users open FORGE at, e.g. https://forge.example.com or http://localhost:8080.
    # The Google redirect URI is built from it, never from the request's Host header.
    public_base_url: str | None = None

    # Single-user local mode (ADR 0030): no login page; every visit is signed in as the local
    # owner. Only for FORGE running on your own computer. Requests from public addresses or
    # for a non-localhost host name are refused even when this is on.
    local_mode: bool = False
    local_owner_name: str = Field(default="Local owner", min_length=1, max_length=100)

    # Signs the token that pairs forge-agent on the tester's computer with a workspace. Unset:
    # random per start (re-pair after a restart).
    agent_link_secret: SecretStr | None = None

    # A fine-grained GitHub token with read-only access to the repositories FORGE watches (the
    # Today page). Used only in LOCAL_MODE, because it is the owner's own token.
    github_watch_token: SecretStr | None = None

    # The owner's own ClickUp token (pk_...), for sending checklist lines to a ClickUp list. Used
    # only in LOCAL_MODE. ClickUp can't limit these tokens, so FORGE limits itself to one list.
    clickup_token: SecretStr | None = None

    # Where files from imported chats are saved: Downloads/Forge on the user's PC, mounted into
    # the container. Used only in LOCAL_MODE. Without it, chats are imported without their files.
    files_dir: Path | None = None

    # Where the owner's phone finds this PC, with commas: "MYPC.local:8090,192.168.1.5:8090". Set by
    # ``forge phone on``. Empty: phones can't be connected.
    phone_addresses: str = ""

    # The 64-digit key of the owner's encrypted WhatsApp backups. It opens the nightly backup that
    # the phone sends; only the chats ticked there are read. Used only in LOCAL_MODE.
    whatsapp_backup_key: SecretStr | None = None

    @field_validator("database_url", "migration_database_url")
    @classmethod
    def _require_asyncpg(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("postgresql+asyncpg://"):
            raise ValueError("DATABASE_URL must use the postgresql+asyncpg:// driver")
        return value

    @field_validator("public_base_url")
    @classmethod
    def _check_public_base_url(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not value.startswith(("https://", "http://")) or "?" in value or "#" in value:
            raise ValueError("PUBLIC_BASE_URL must be an http(s) address without query or fragment")
        return value.rstrip("/")

    @field_validator("google_client_id")
    @classmethod
    def _blank_is_unset(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None

    @model_validator(mode="after")
    def _some_way_to_sign_in(self) -> "Settings":
        if not (self.password_auth_enabled or self.google_enabled or self.local_mode):
            raise ValueError(
                "No sign-in method: keep PASSWORD_AUTH_ENABLED=true, configure Google "
                "(GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, PUBLIC_BASE_URL) or set LOCAL_MODE=true"
            )
        return self

    @property
    def google_enabled(self) -> bool:
        secret = self.google_client_secret.get_secret_value() if self.google_client_secret else ""
        return bool(self.google_client_id and secret and self.public_base_url)

    @property
    def google_redirect_uri(self) -> str:
        return f"{self.public_base_url}/api/v1/auth/google/callback"

    @property
    def effective_migration_url(self) -> str:
        return self.migration_database_url or self.database_url


@lru_cache
def get_settings() -> Settings:
    """Settings are read once per process."""
    return Settings()  # type: ignore[call-arg]  # values come from the environment
