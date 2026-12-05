"""Database engine and per-request sessions. The declarative base lives in forge_core.db."""

from collections.abc import AsyncIterator
from typing import Any

from fastapi import Request
from sqlalchemy import event, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, SessionTransaction

from forge_core.db import Base

# Postgres row-level security policies read this setting (MVP ADR-003).
WORKSPACE_SETTING = "app.workspace_id"
_SET_WORKSPACE_SQL = text("SELECT set_config(:name, :value, true)")  # true = transaction-local


def create_engine(database_url: str, *, echo: bool = False) -> AsyncEngine:
    return create_async_engine(
        database_url,
        echo=echo,
        pool_pre_ping=True,  # drop dead connections instead of failing the next request
    )


def create_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    # expire_on_commit=False lets a handler read an object after committing it
    # without an extra round trip (and without lazy loads, which async forbids).
    return async_sessionmaker(engine, expire_on_commit=False)


async def set_workspace(db: AsyncSession, workspace_id: str) -> None:
    """Scope this session to one workspace for row-level security.

    Applies to the current transaction now, and (through the listener below) to every later
    transaction on the session, because services commit and a new transaction starts after.
    """
    db.info["workspace_id"] = workspace_id
    await db.execute(_SET_WORKSPACE_SQL, {"name": WORKSPACE_SETTING, "value": workspace_id})


@event.listens_for(Session, "after_begin")
def _apply_workspace_on_begin(
    session: Session, transaction: SessionTransaction, connection: Connection, *_: Any
) -> None:
    workspace_id = session.info.get("workspace_id")
    if workspace_id is not None:
        connection.execute(_SET_WORKSPACE_SQL, {"name": WORKSPACE_SETTING, "value": workspace_id})


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one session per request.

    Services commit explicitly. Anything not committed is rolled back when the
    request ends, so a failed request never leaves half-written data.
    """
    sessionmaker: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with sessionmaker() as session:
        yield session


__all__ = [
    "WORKSPACE_SETTING",
    "Base",
    "create_engine",
    "create_sessionmaker",
    "get_session",
    "set_workspace",
]
