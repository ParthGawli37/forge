"""The background worker that executes queued runs (ADR 0032).

It claims runs through ``core_claim_agent_runs`` (a database function that moves a queued run,
or one whose lease ran out, to ``running`` with a fresh lease), then executes each claimed run in
its own session scoped to the run's workspace, exactly like a request would be. Postgres is the
queue: ``FOR UPDATE SKIP LOCKED`` lets several API processes run a worker each without taking
the same run twice, and an expired lease returns a run whose worker died.

The host supplies the session factory, how to scope a session to a workspace (row-level
security), and how to build the tools' environment. ``run_once`` is the unit of work, so tests
drive the worker step by step without a background task.
"""

import asyncio
import contextlib
import logging
import uuid
from collections.abc import Awaitable, Callable

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge_core.runtime import service
from forge_core.runtime.models import AgentRun
from forge_core.runtime.planner import Planner
from forge_core.runtime.tools import ToolEnv

logger = logging.getLogger(__name__)

type Sessions = Callable[[], async_sessionmaker[AsyncSession]]
type Scope = Callable[[AsyncSession, uuid.UUID], Awaitable[None]]
type BuildEnv = Callable[[AsyncSession, uuid.UUID, uuid.UUID], ToolEnv]

_CLAIM = text("SELECT workspace_id, run_id FROM core_claim_agent_runs(:lease, :batch)")


class RunWorker:
    def __init__(
        self,
        sessions: Sessions,
        planner: Planner,
        scope: Scope,
        build_env: BuildEnv,
        *,
        lease_seconds: int = service.LEASE_SECONDS,
        batch: int = 5,
        idle_seconds: float = 2.0,
    ) -> None:
        self._sessions = sessions
        self._planner = planner
        self._scope = scope
        self._build_env = build_env
        self._lease = lease_seconds
        self._batch = batch
        self._idle = idle_seconds
        self._wake = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def wake(self) -> None:
        """Called after a run is queued so it starts now instead of at the next poll."""
        self._wake.set()

    async def run_once(self) -> int:
        """Claim up to ``batch`` runs and execute them. Returns how many were claimed."""
        async with self._sessions()() as db:
            claimed = (await db.execute(_CLAIM, {"lease": self._lease, "batch": self._batch})).all()
            await db.commit()
        for workspace_id, run_id in claimed:
            await self._execute(workspace_id, run_id)
        return len(claimed)

    async def drain(self, limit: int = 100) -> None:
        """Run until nothing is claimable (tests and shutdown)."""
        for _ in range(limit):
            if await self.run_once() == 0:
                return

    async def _execute(self, workspace_id: uuid.UUID, run_id: uuid.UUID) -> None:
        async with self._sessions()() as db:
            try:
                await self._scope(db, workspace_id)
                created_by = await db.scalar(
                    select(AgentRun.created_by).where(
                        AgentRun.workspace_id == workspace_id, AgentRun.id == run_id
                    )
                )
                if created_by is None:
                    return
                env = self._build_env(db, workspace_id, created_by)
                await service.execute_run(db, self._planner, env, run_id, lease_seconds=self._lease)
            except Exception:
                # The lease runs out and the run is claimed again, up to MAX_ATTEMPTS.
                logger.exception("run execution failed", extra={"run_id": str(run_id)})
                await db.rollback()

    async def _serve(self) -> None:
        while True:
            self._wake.clear()  # before claiming, so a wake during the claim is not lost
            try:
                claimed = await self.run_once()
            except Exception:
                logger.exception("run worker poll failed")
                claimed = 0
            if claimed:
                continue
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=self._idle)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._serve(), name="forge-run-worker")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
