"""The link between FORGE and the forge-agent on the tester's computer.

The agent connects outbound (``forge-agent connect``) with a workspace token, long-polls for
jobs and posts results back. FORGE never connects to the tester's computer, so it works the
same from a docker container, a laptop or a server.

The broker lives in this process's memory: one local install runs one API process. Jobs are
short-lived (a chat turn); nothing here needs to survive a restart.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import secrets
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from forge_app.settings import Settings

TOKEN_PREFIX = "fga1"  # noqa: S105 - a format marker, not a secret
JOB_TIMEOUT_S = 15 * 60  # a suite run can take a while
QUEUE_TIMEOUT_S = 120  # a job the agent hasn't picked up by then is dropped
SEEN_TIMEOUT_S = 75  # the agent says hello at least every 30 s
MAX_JOBS_KEPT = 50


def link_secret(settings: Settings) -> bytes:
    """Stable across restarts when a server key is configured; otherwise per process."""
    if settings.agent_link_secret:
        return settings.agent_link_secret.get_secret_value().encode()
    if settings.provider_keys_encryption_key:
        base = settings.provider_keys_encryption_key.get_secret_value().split(",")[0].strip()
        return hashlib.sha256(b"forge-agent-link|" + base.encode()).digest()
    return secrets.token_bytes(32)


def make_token(secret: bytes, workspace_id: uuid.UUID) -> str:
    mac = hmac.new(secret, workspace_id.hex.encode(), hashlib.sha256).hexdigest()
    return f"{TOKEN_PREFIX}.{workspace_id.hex}.{mac}"


def read_token(secret: bytes, token: str) -> uuid.UUID | None:
    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != TOKEN_PREFIX:
        return None
    try:
        workspace_id = uuid.UUID(hex=parts[1])
    except ValueError:
        return None
    expected = make_token(secret, workspace_id)
    return workspace_id if hmac.compare_digest(expected, token.strip()) else None


@dataclass
class Job:
    id: str
    kind: str
    args: dict[str, Any]
    status: str = "queued"  # queued, running, done, failed
    result: dict[str, Any] | None = None
    created: float = field(default_factory=time.monotonic)


@dataclass
class Link:
    inventory: dict[str, Any] = field(default_factory=dict)
    seen: float = 0.0
    queue: list[Job] = field(default_factory=list)
    jobs: dict[str, Job] = field(default_factory=dict)
    wake: asyncio.Event = field(default_factory=asyncio.Event)

    @property
    def connected(self) -> bool:
        return self.seen > 0 and time.monotonic() - self.seen < SEEN_TIMEOUT_S


class AgentHub:
    def __init__(self, secret: bytes) -> None:
        self.secret = secret
        self._links: dict[uuid.UUID, Link] = {}

    def link(self, workspace_id: uuid.UUID) -> Link:
        return self._links.setdefault(workspace_id, Link())

    def hello(self, workspace_id: uuid.UUID, inventory: dict[str, Any]) -> None:
        link = self.link(workspace_id)
        link.inventory = inventory
        link.seen = time.monotonic()

    def submit(self, workspace_id: uuid.UUID, kind: str, args: dict[str, Any]) -> Job:
        link = self.link(workspace_id)
        job = Job(id=uuid.uuid4().hex, kind=kind, args=args)
        link.jobs[job.id] = job
        link.queue.append(job)
        finished = [k for k, j in link.jobs.items() if j.status in ("done", "failed")]
        for old in finished[: max(0, len(link.jobs) - MAX_JOBS_KEPT)]:
            link.jobs.pop(old, None)
        link.wake.set()
        return job

    async def next_job(self, workspace_id: uuid.UUID, wait_s: float) -> Job | None:
        link = self.link(workspace_id)
        link.seen = time.monotonic()
        deadline = time.monotonic() + wait_s
        while True:
            while link.queue and self._expire(link.queue[0]):
                link.queue.pop(0)
            if link.queue:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return None
            link.wake.clear()
            try:
                await asyncio.wait_for(link.wake.wait(), timeout=remaining)
            except TimeoutError:
                return None
        job = link.queue.pop(0)
        job.status = "running"
        job.created = time.monotonic()  # the run deadline counts from pick-up
        link.seen = time.monotonic()
        return job

    def finish(
        self, workspace_id: uuid.UUID, job_id: str, ok: bool, result: dict[str, Any]
    ) -> bool:
        link = self.link(workspace_id)
        link.seen = time.monotonic()
        job = link.jobs.get(job_id)
        if job is None or job.status != "running" or self._expire(job):
            return False
        job.status = "done" if ok else "failed"
        job.result = result
        return True

    @staticmethod
    def _expire(job: Job) -> bool:
        age = time.monotonic() - job.created
        limit = {"queued": QUEUE_TIMEOUT_S, "running": JOB_TIMEOUT_S}.get(job.status)
        if limit is None or age <= limit:
            return False
        job.status = "failed"
        job.result = {"error": "The agent did not answer in time."}
        return True

    def get(self, workspace_id: uuid.UUID, job_id: str) -> Job | None:
        job = self.link(workspace_id).jobs.get(job_id)
        if job is not None:
            self._expire(job)
        return job
