"""Role matrix: what a Member may and may not do inside a workspace they belong to.

Every route in the isolation matrix is checked with a Member's session in the Owner's workspace:
routes in OWNER_ONLY or AUTHOR_OR_OWNER must answer 403 (the data belongs to the Owner here), and
every other route must not answer 403 or a server error. So a new route is classified the moment
it is added to the isolation matrix, which the route meta-test already demands.
"""

import pytest

from tests.integration.test_isolation import (
    DAY,
    ISOLATION_CASES,
    W,
    World,
    _send,
    world,  # noqa: F401  (pytest fixture)
)

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

# Workspace administration (ADR-003).
OWNER_ONLY = {
    ("PATCH", W),
    ("POST", f"{W}/members"),
    ("PATCH", f"{W}/members/{{owner_id}}"),
    ("DELETE", f"{W}/members/{{owner_id}}"),  # a Member may remove only themselves
    # The monitor is the Owner's own work feed: Members can't even read it.
    ("GET", f"{W}/monitor?{DAY}"),
    ("POST", f"{W}/monitor/sources"),
    ("POST", f"{W}/monitor/sources/{{source_id}}/check"),
    ("DELETE", f"{W}/monitor/sources/{{source_id}}"),
    ("PUT", f"{W}/monitor/task-list"),
    ("POST", f"{W}/monitor/task-list/sync"),
    ("DELETE", f"{W}/monitor/task-list"),
    ("GET", f"{W}/monitor/search?q=login"),
    ("POST", f"{W}/monitor/chats"),
    ("PUT", f"{W}/monitor/inbox"),
    ("DELETE", f"{W}/monitor/inbox"),
    ("PUT", f"{W}/monitor/alerts"),
    ("PUT", f"{W}/monitor/alerts/chats"),
    ("DELETE", f"{W}/monitor/alerts/gaps"),
    ("DELETE", f"{W}/monitor/alerts"),
    ("POST", f"{W}/monitor/phones"),
    ("DELETE", f"{W}/monitor/phones/{{phone_id}}"),
    ("POST", f"{W}/monitor/items/{{item_id}}/dismiss"),
    ("GET", f"{W}/monitor/files/{{file_id}}"),
    ("POST", f"{W}/monitor/checklist"),
    ("PATCH", f"{W}/monitor/checklist/{{line_id}}"),
    ("DELETE", f"{W}/monitor/checklist/{{line_id}}"),
    # AI actors and their tokens (ADR 0040). Members may only list actors.
    ("POST", f"{W}/actors"),
    ("PATCH", f"{W}/actors/{{actor_id}}"),
    ("DELETE", f"{W}/actors/{{actor_id}}"),
    ("GET", f"{W}/actors/{{actor_id}}/tokens"),
    ("POST", f"{W}/actors/{{actor_id}}/tokens"),
    ("DELETE", f"{W}/actors/{{actor_id}}/tokens/{{token_id}}"),
    ("GET", f"{W}/actors/{{actor_id}}/permissions"),
    ("PUT", f"{W}/actors/{{actor_id}}/permissions/list_projects"),
}
# Allowed for whoever created the thing, and for Owners. The Owner created these in the fixture.
AUTHOR_OR_OWNER = {
    ("POST", f"{W}/runs/{{run_id}}/approve"),
    ("POST", f"{W}/runs/{{run_id}}/reject"),
    ("POST", f"{W}/runs/{{run_id}}/pause"),
    ("POST", f"{W}/runs/{{run_id}}/resume"),
    ("POST", f"{W}/runs/{{run_id}}/cancel"),
    ("POST", f"{W}/runs/{{run_id}}/retry"),
    ("DELETE", f"{W}/defects/{{defect_id}}"),
    ("DELETE", f"{W}/defects/{{defect_id}}/attachments/{{attachment_id}}"),
    ("DELETE", f"{W}/documents/{{document_id}}"),
}


async def _join_as_member(w: World) -> None:
    ws = f"/api/v1/w/{w.alice.workspace_id}"
    added = await w.alice.client.post(f"{ws}/members", json={"email": w.bob.email})
    assert added.status_code == 201, added.text
    assert added.json()["role"] == "member"


def test_every_restricted_route_is_in_the_isolation_matrix() -> None:
    known = {(m, t) for m, t, _ in ISOLATION_CASES}
    assert OWNER_ONLY.issubset(known) and AUTHOR_OR_OWNER.issubset(known)


@pytest.mark.parametrize(("method", "template", "body"), ISOLATION_CASES)
async def test_member_permissions_follow_the_role_matrix(
    world: World,  # noqa: F811
    method: str,
    template: str,
    body: dict[str, object] | None,
) -> None:
    await _join_as_member(world)
    path = template.format(workspace_id=world.alice.workspace_id, **world.ids())

    response = await _send(world.bob, method, path, body)

    if (method, template) in OWNER_ONLY | AUTHOR_OR_OWNER:
        assert response.status_code == 403, f"{method} {path} -> {response.status_code}"
        assert response.json()["error"]["code"] == "forbidden"
    else:
        assert response.status_code != 403 and response.status_code < 500, (
            f"{method} {path} -> {response.status_code}: {response.text[:200]}"
        )
