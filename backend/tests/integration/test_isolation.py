"""Cross-workspace isolation: a non-member gets 404 on every workspace route.

ISOLATION_CASES must list every route under /w/{workspace_id}. A route added without a case
here fails test_every_workspace_route_has_an_isolation_case, so isolation cannot be forgotten.
"""

from collections.abc import AsyncIterator

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute

from tests.integration.helpers import Actor, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

WS = "{workspace_id}"
ISOLATION_CASES: list[tuple[str, str, dict[str, object] | None]] = [
    ("GET", f"/api/v1/w/{WS}", None),
    ("PATCH", f"/api/v1/w/{WS}", {"name": "taken over"}),
    ("GET", f"/api/v1/w/{WS}/members", None),
    ("POST", f"/api/v1/w/{WS}/members", {"email": "bob@example.com"}),
    ("PATCH", f"/api/v1/w/{WS}/members/{{owner_id}}", {"role": "member"}),
    ("DELETE", f"/api/v1/w/{WS}/members/{{owner_id}}", None),
]


@pytest.fixture
async def actors(app: FastAPI) -> AsyncIterator[tuple[Actor, Actor]]:
    alice = await register_actor(app, "Alice")
    bob = await register_actor(app, "Bob")
    yield alice, bob
    await alice.client.aclose()
    await bob.client.aclose()


@pytest.mark.parametrize(("method", "template", "body"), ISOLATION_CASES)
async def test_non_member_gets_404(
    actors: tuple[Actor, Actor], method: str, template: str, body: dict[str, object] | None
) -> None:
    alice, bob = actors
    path = template.format(workspace_id=alice.workspace_id, owner_id=alice.user_id)

    response = await bob.client.request(method, path, json=body)

    assert response.status_code == 404, f"{method} {path} -> {response.status_code}"
    # And nothing changed for Alice.
    mine = (await alice.client.get(f"/api/v1/w/{alice.workspace_id}/members")).json()
    assert [(m["email"], m["role"]) for m in mine] == [("alice@example.com", "owner")]


async def test_unknown_workspace_id_is_404_not_500(actors: tuple[Actor, Actor]) -> None:
    alice, _ = actors

    response = await alice.client.get("/api/v1/w/00000000-0000-0000-0000-000000000000")

    assert response.status_code == 404


def test_every_workspace_route_has_an_isolation_case(unit_app: FastAPI) -> None:
    covered = {(method, template) for method, template, _ in ISOLATION_CASES}
    missing = []
    for route in unit_app.routes:
        if isinstance(route, APIRoute) and "/w/{workspace_id}" in route.path:
            for method in route.methods:
                template = route.path.replace("{user_id}", "{owner_id}")
                if (method, template) not in covered:
                    missing.append(f"{method} {route.path}")
    assert not missing, f"Add isolation cases for: {missing}"
