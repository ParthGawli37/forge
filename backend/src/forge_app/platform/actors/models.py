import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    LargeBinary,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from forge_core.db import Base


class ActorKind(enum.StrEnum):
    LLM_CLIENT = "llm_client"  # Claude, GPT, Gemini connecting through MCP or the API
    AGENT = "agent"  # Sentinel and other autonomous agents
    SERVICE = "service"  # scripts and integrations


KINDS = ", ".join(f"'{k.value}'" for k in ActorKind)


class Actor(Base):
    """A non-human collaborator. ``app_`` table: tenancy machinery, read before a workspace is
    chosen (token sign-in), so every query filters by ``workspace_id`` in the service."""

    __tablename__ = "app_actors"
    __table_args__ = (
        UniqueConstraint("workspace_id", "name"),
        CheckConstraint(f"kind IN ({KINDS})", name="kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_workspaces.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(100))
    # Free text such as anthropic, openai, google, sentinel or custom. Informational only.
    provider: Mapped[str] = mapped_column(String(40), default="", server_default="")
    description: Mapped[str] = mapped_column(String(500), default="", server_default="")
    # The person accountable for what the actor does; its requests act on their behalf.
    responsible_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ActorToken(Base):
    """A bearer token for one actor. Only the SHA-256 of the secret is stored."""

    __tablename__ = "app_actor_tokens"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_actors.id", ondelete="CASCADE"), index=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(100))
    token_hash: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    # The first characters of the secret, so a person can tell tokens apart. Not a secret.
    prefix: Mapped[str] = mapped_column(String(16))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ActorGrant(Base):
    """An Owner's allow / ask / deny for one actor and one capability (ADR 0041). Without a
    row the capability's effect decides: reads allow, writes ask, external calls deny."""

    __tablename__ = "app_actor_grants"
    __table_args__ = (CheckConstraint("decision IN ('allow', 'ask', 'deny')", name="decision"),)

    actor_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_actors.id", ondelete="CASCADE"), primary_key=True
    )
    capability: Mapped[str] = mapped_column(String(80), primary_key=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_workspaces.id", ondelete="CASCADE"), index=True
    )
    decision: Mapped[str] = mapped_column(String(5))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
