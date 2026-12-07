import enum
import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from forge_core.db import Base


class Role(enum.StrEnum):
    OWNER = "owner"
    MEMBER = "member"


class Workspace(Base):
    __tablename__ = "app_workspaces"
    __table_args__ = (
        CheckConstraint(
            "max_autonomy IN ('assist', 'supervised', 'autonomous')", name="max_autonomy"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(100))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("app_users.id", ondelete="SET NULL")
    )
    # The most a run in this workspace may do without asking (ADR 0033). Owners change it.
    max_autonomy: Mapped[str] = mapped_column(
        String(12), default="supervised", server_default="supervised"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Membership(Base):
    __tablename__ = "app_memberships"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("app_users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    # Stored as text with a CHECK constraint: adding a role later is a one-line migration.
    role: Mapped[Role] = mapped_column(
        Enum(
            Role,
            name="workspace_role",
            native_enum=False,
            create_constraint=True,
            length=20,
            values_callable=lambda roles: [r.value for r in roles],
        )
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
