"""Monitor tables (prefix ``core_``), workspace-owned and guarded by RLS."""

import uuid
from datetime import datetime, time
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    Time,
    UniqueConstraint,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from forge_core.conversation.models import HOST_USERS, HOST_WORKSPACES
from forge_core.db import Base


class WatchSource(Base):
    """Something FORGE watches: a GitHub repository or a WhatsApp chat."""

    __tablename__ = "core_watch_sources"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("workspace_id", "kind", "name"),
        CheckConstraint("status IN ('waiting', 'ok', 'partial', 'error')", name="status"),
        Index("ix_core_watch_sources_due", "next_check_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    # Chats only: the user's own names there, separated by commas.
    me: Mapped[str] = mapped_column(String(200), default="", server_default="")
    status: Mapped[str] = mapped_column(String(10), default="waiting", server_default="waiting")
    last_error: Mapped[str | None] = mapped_column(String(300))
    # Everything up to this moment has been read, so the next check catches up from here.
    checked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_check_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey(HOST_USERS, ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WatchItem(Base):
    """One thing that happened in a source. Never edited; ``external_id`` makes it unique."""

    __tablename__ = "core_watch_items"
    __table_args__ = (
        UniqueConstraint("workspace_id", "id"),
        UniqueConstraint("source_id", "external_id"),
        ForeignKeyConstraint(
            ["workspace_id", "source_id"],
            ["core_watch_sources.workspace_id", "core_watch_sources.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("review IN ('', 'open', 'kept', 'dismissed')", name="review"),
        Index("ix_core_watch_items_time", "workspace_id", "occurred_at"),
        Index("ix_core_watch_items_open", "workspace_id", postgresql_where=text("review = 'open'")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    source_id: Mapped[uuid.UUID]
    external_id: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20))  # commit, pull, issue, comment, review, message
    action: Mapped[str] = mapped_column(String(30))  # opened, merged, pushed, ...
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text, default="", server_default="")
    author: Mapped[str] = mapped_column(String(100), default="", server_default="")
    url: Mapped[str] = mapped_column(String(500), default="", server_default="")
    # What the item is about ("#214"): items with the same topic are shown together.
    topic: Mapped[str] = mapped_column(String(100), default="", server_default="")
    # Why it needs the user, in a few words; empty when it doesn't.
    reason: Mapped[str] = mapped_column(String(100), default="", server_default="")
    # Set when FORGE wasn't sure it needs the user: open until they keep or dismiss it.
    review: Mapped[str] = mapped_column(String(10), default="", server_default="")
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WatchFile(Base):
    """A file sent in a chat. The bytes are in the FORGE folder; ``text`` makes it searchable."""

    __tablename__ = "core_watch_files"
    __table_args__ = (
        UniqueConstraint("item_id"),
        ForeignKeyConstraint(
            ["workspace_id", "item_id"],
            ["core_watch_items.workspace_id", "core_watch_items.id"],
            ondelete="CASCADE",
        ),
        Index("ix_core_watch_files_workspace", "workspace_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID]
    item_id: Mapped[uuid.UUID]
    name: Mapped[str] = mapped_column(String(200))
    path: Mapped[str] = mapped_column(String(500))  # inside the FORGE folder, with "/"
    size: Mapped[int] = mapped_column(BigInteger)
    text: Mapped[str] = mapped_column(Text, default="", server_default="")


class ChecklistItem(Base):
    """A line to tick off, written by the user or made from an item that needs them."""

    __tablename__ = "core_checklist_items"
    __table_args__ = (
        UniqueConstraint("watch_item_id"),
        ForeignKeyConstraint(
            ["workspace_id", "watch_item_id"],
            ["core_watch_items.workspace_id", "core_watch_items.id"],
            ondelete="CASCADE",
        ),
        Index("ix_core_checklist_items_open", "workspace_id", "done_at"),
        Index("ix_core_checklist_items_task", "workspace_id", "task_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"))
    watch_item_id: Mapped[uuid.UUID | None]
    title: Mapped[str] = mapped_column(String(300))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The task made from this line in the connected list (see ``tasks.py``).
    task_list_id: Mapped[str | None] = mapped_column(String(40))
    task_id: Mapped[str | None] = mapped_column(String(40))
    task_url: Mapped[str] = mapped_column(String(500), default="", server_default="")
    task_done: Mapped[bool] = mapped_column(default=False, server_default=false())
    task_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SeenMessage(Base):
    """A chat message FORGE has read. Only a fingerprint: the words are kept in ``WatchItem``, and
    only when the message needs the user."""

    __tablename__ = "core_seen_messages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["workspace_id", "source_id"],
            ["core_watch_sources.workspace_id", "core_watch_sources.id"],
            ondelete="CASCADE",
        ),
        Index("ix_core_seen_messages_workspace", "workspace_id", "source_id"),
    )

    source_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[uuid.UUID]
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # From an alert on the PC, which has the time it arrived there and not when it was sent.
    approximate: Mapped[bool] = mapped_column(default=False, server_default="false")


class ChatInbox(Base):
    """Set up once by the user to have chat exports read from one folder on their PC."""

    __tablename__ = "core_chat_inboxes"
    __table_args__ = (UniqueConstraint("folder"),)  # one PC has one folder, for one workspace

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"), primary_key=True
    )
    folder: Mapped[str] = mapped_column(String(50), default="Inbox", server_default="Inbox")
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_USERS, ondelete="CASCADE"))
    me: Mapped[str] = mapped_column(String(200))  # the user's names in chats, with commas
    zone: Mapped[str] = mapped_column(String(64))
    remind_at: Mapped[time | None] = mapped_column(Time)  # local time
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The last imports: names, counts and errors. Never message text.
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")


class ChatAlerts(Base):
    """Set up once by the user to have WhatsApp's alerts on their PC read."""

    __tablename__ = "core_chat_alerts"
    __table_args__ = (UniqueConstraint("pc"),)  # one PC's alerts go to one workspace

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"), primary_key=True
    )
    pc: Mapped[str] = mapped_column(String(10), default="this", server_default="this")
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_USERS, ondelete="CASCADE"))
    me: Mapped[str] = mapped_column(String(200))  # the user's names in chats, with commas
    heard_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # from the script
    # When it last looked with Phone Link open. A longer pause becomes a gap.
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    link_open: Mapped[bool] = mapped_column(default=False, server_default="false")
    # When any alert came from the phone. Whether the phone is connected can't be known.
    last_alert_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Times nobody looked: from, to, and the picked chats that no export has filled since.
    gaps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    # Chats that showed an alert: name, group, picked, at. Only picked ones are read.
    chats: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")


class Phone(Base):
    """The user's own phone, which passes on new messages of the chats they picked.

    Its key is not stored here: the host makes it from its own secret and this id.
    """

    __tablename__ = "core_phones"
    __table_args__ = (Index("ix_core_phones_workspace", "workspace_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey(HOST_USERS, ondelete="CASCADE"))
    me: Mapped[str] = mapped_column(String(200))  # the user's own names, separated by commas
    # Goes up with every delivery, so an old one can't be sent again by someone else.
    counter: Mapped[int] = mapped_column(BigInteger, default=0, server_default="0")
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When FORGE last tried to read WhatsApp's nightly backup from it, and what went wrong.
    backup_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    backup_note: Mapped[str] = mapped_column(String(300), default="", server_default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TaskList(Base):
    """The list in the user's task app (ClickUp) that checklist lines are sent to."""

    __tablename__ = "core_task_lists"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey(HOST_WORKSPACES, ondelete="CASCADE"), primary_key=True
    )
    list_id: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(200))
    # Whether tasks hold the words of the message, or only say where it was.
    with_text: Mapped[bool] = mapped_column(default=True, server_default=true())
    last_error: Mapped[str | None] = mapped_column(String(300))
    # Changes made in the app up to this moment have been read.
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_sync_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
