"""The background task that checks watched repositories every few minutes.

``core_claim_watch_sources`` hands out the sources that are due and books their next check, so
two API processes never check the same source at once. No database transaction is open while
GitHub answers.
"""

import asyncio
import contextlib
import logging
import uuid
from datetime import datetime
from typing import Any

import httpx
from sqlalchemy import text

from forge_app.monitor.github import GitHubError, GitHubReader
from forge_app.platform.db import set_workspace
from forge_app.settings import Settings
from forge_core.monitor import service as monitor

logger = logging.getLogger(__name__)

CHECK_EVERY_SECONDS = 5 * 60
IDLE_SECONDS = 15
CHECK_TIMEOUT_SECONDS = 4 * 60  # less than CHECK_EVERY_SECONDS, so checks never overlap
BATCH = 5
_CLAIM = text(
    "SELECT workspace_id, source_id, name, checked_until"
    " FROM core_claim_watch_sources('github', :every, :batch)"
)


def github_state(settings: Settings) -> str:
    """Whether watching GitHub can work here: ready, needs_local_mode, needs_token or bad_token.

    The token is the owner's own and belongs to the whole install, so it is used only in local
    mode, where nobody else can sign up and read a private repository through it.
    """
    if not settings.local_mode:
        return "needs_local_mode"
    token = settings.github_watch_token
    value = token.get_secret_value().strip() if token else ""
    if not value:
        return "needs_token"
    # Classic tokens can't be limited to one repository or to reading.
    return "ready" if value.startswith("github_pat_") else "bad_token"


class GitHubPoller:
    def __init__(self, app_state: Any) -> None:
        self._state = app_state  # read on every use, so tests can swap the session factory
        self.transport: httpx.AsyncBaseTransport | None = None
        self._wake = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def wake(self) -> None:
        self._wake.set()

    async def run_once(self) -> int:
        """Check up to ``BATCH`` sources that are due. Returns how many."""
        settings: Settings = self._state.settings
        if github_state(settings) != "ready" or settings.github_watch_token is None:
            return 0
        reader = GitHubReader(
            settings.github_watch_token.get_secret_value().strip(), transport=self.transport
        )
        async with self._state.sessionmaker() as db:
            due = (await db.execute(_CLAIM, {"every": CHECK_EVERY_SECONDS, "batch": BATCH})).all()
            await db.commit()
        for workspace_id, source_id, name, checked_until in due:
            await self._check(reader, workspace_id, source_id, name, checked_until)
        return len(due)

    async def _check(
        self,
        reader: GitHubReader,
        workspace_id: uuid.UUID,
        source_id: uuid.UUID,
        name: str,
        checked_until: datetime | None,
    ) -> None:
        error, found = None, None
        try:
            async with asyncio.timeout(CHECK_TIMEOUT_SECONDS):
                found = await reader.read(name, checked_until)
        except GitHubError as exc:
            error = str(exc)
        except TimeoutError:
            error = "GitHub took too long to answer. FORGE will try again soon."
        except Exception:
            logger.exception("watch check failed", extra={"source_id": str(source_id)})
            error = "FORGE could not read what GitHub sent."
        try:
            async with self._state.sessionmaker() as db:
                await set_workspace(db, str(workspace_id))
                if found is None:
                    await monitor.record_failure(db, workspace_id, source_id, error or "")
                else:
                    await monitor.record(
                        db,
                        workspace_id,
                        source_id,
                        found.items,
                        checked_until=found.checked_until,
                        note=found.note,
                    )
        except Exception:
            # checked_until did not move, so the next check reads the same period again.
            logger.exception("storing a watch check failed", extra={"source_id": str(source_id)})

    async def _serve(self) -> None:
        while True:
            self._wake.clear()  # before claiming, so a wake during the claim is not lost
            try:
                await self.run_once()
            except Exception:
                logger.exception("watch poll failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._wake.wait(), timeout=IDLE_SECONDS)

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._serve(), name="forge-github-poller")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
