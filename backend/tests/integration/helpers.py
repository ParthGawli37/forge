"""Shared helpers for integration tests."""

from dataclasses import dataclass

import httpx
from fastapi import FastAPI

from tests.integration.conftest import make_client

PASSWORD = "correct horse battery"


@dataclass
class Actor:
    """A registered user with their own logged-in client and personal workspace."""

    client: httpx.AsyncClient
    user_id: str
    workspace_id: str
    email: str


async def register_actor(app: FastAPI, name: str) -> Actor:
    client = make_client(app)
    email = f"{name.lower()}@example.com"
    response = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": PASSWORD, "display_name": name}
    )
    assert response.status_code == 201, response.text
    me = (await client.get("/api/v1/auth/me")).json()
    return Actor(
        client=client, user_id=me["id"], workspace_id=me["workspaces"][0]["id"], email=email
    )


async def drain_runs(app: FastAPI) -> None:
    """Let the run worker execute every queued run (the tests turn its background task off)."""
    await app.state.run_worker.drain()
