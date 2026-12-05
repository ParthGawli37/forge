from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI

from tests.integration.helpers import Actor, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


@pytest.fixture
async def alice(app: FastAPI) -> AsyncIterator[Actor]:
    actor = await register_actor(app, "Alice")
    yield actor
    await actor.client.aclose()


def ws(actor: Actor) -> str:
    return f"/api/v1/w/{actor.workspace_id}"


async def make_project(client: httpx.AsyncClient, base: str, name: str = "Checkout") -> str:
    response = await client.post(f"{base}/projects", json={"name": name, "description": "Payments"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def test_project_crud(alice: Actor) -> None:
    base = ws(alice)
    project_id = await make_project(alice.client, base)

    listed = (await alice.client.get(f"{base}/projects")).json()
    assert listed["total"] == 1
    assert listed["items"][0]["name"] == "Checkout"

    renamed = await alice.client.patch(f"{base}/projects/{project_id}", json={"name": "Payments"})
    assert renamed.json()["name"] == "Payments"
    assert renamed.json()["description"] == "Payments"  # untouched fields stay

    assert (await alice.client.delete(f"{base}/projects/{project_id}")).status_code == 204
    assert (await alice.client.get(f"{base}/projects/{project_id}")).status_code == 404


async def test_test_case_lifecycle_with_steps(alice: Actor) -> None:
    base = ws(alice)
    project_id = await make_project(alice.client, base)

    created = await alice.client.post(
        f"{base}/projects/{project_id}/test-cases",
        json={
            "title": "Pay with a valid card",
            "preconditions": "Cart has one item",
            "steps": [
                {"action": "Enter card 4242 4242 4242 4242", "expected": "Card accepted"},
                {"action": "Confirm", "expected": "Order placed"},
            ],
            "priority": "high",
        },
    )
    assert created.status_code == 201
    case = created.json()
    assert case["status"] == "draft"
    assert [s["action"] for s in case["steps"]][1] == "Confirm"
    assert all(s["id"] for s in case["steps"])  # server assigns step ids

    updated = await alice.client.patch(f"{base}/test-cases/{case['id']}", json={"status": "ready"})
    assert updated.json()["status"] == "ready"
    assert updated.json()["steps"] == case["steps"]

    ready = await alice.client.get(f"{base}/projects/{project_id}/test-cases?status=ready")
    drafts = await alice.client.get(f"{base}/projects/{project_id}/test-cases?status=draft")
    assert ready.json()["total"] == 1
    assert drafts.json()["total"] == 0


async def test_suites_group_cases_and_deleting_a_suite_keeps_its_cases(alice: Actor) -> None:
    base = ws(alice)
    project_id = await make_project(alice.client, base)
    suite = (
        await alice.client.post(f"{base}/projects/{project_id}/suites", json={"name": "Smoke"})
    ).json()
    case = (
        await alice.client.post(
            f"{base}/projects/{project_id}/test-cases",
            json={"title": "Login works", "suite_id": suite["id"]},
        )
    ).json()

    in_suite = await alice.client.get(
        f"{base}/projects/{project_id}/test-cases?suite_id={suite['id']}"
    )
    assert in_suite.json()["total"] == 1

    assert (await alice.client.delete(f"{base}/suites/{suite['id']}")).status_code == 204
    kept = (await alice.client.get(f"{base}/test-cases/{case['id']}")).json()
    assert kept["suite_id"] is None


async def test_a_case_cannot_use_a_suite_from_another_project(alice: Actor) -> None:
    base = ws(alice)
    first = await make_project(alice.client, base, "First")
    second = await make_project(alice.client, base, "Second")
    other_suite = (
        await alice.client.post(f"{base}/projects/{second}/suites", json={"name": "Other"})
    ).json()

    response = await alice.client.post(
        f"{base}/projects/{first}/test-cases",
        json={"title": "Mixed up", "suite_id": other_suite["id"]},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid"


async def test_deleting_a_project_deletes_its_suites_and_cases(alice: Actor) -> None:
    base = ws(alice)
    project_id = await make_project(alice.client, base)
    case = (
        await alice.client.post(f"{base}/projects/{project_id}/test-cases", json={"title": "A"})
    ).json()

    await alice.client.delete(f"{base}/projects/{project_id}")

    assert (await alice.client.get(f"{base}/test-cases/{case['id']}")).status_code == 404


async def test_pagination_and_validation(alice: Actor) -> None:
    base = ws(alice)
    for name in ("A", "B", "C"):
        await make_project(alice.client, base, name)

    page = (await alice.client.get(f"{base}/projects?limit=2&offset=1")).json()

    assert [p["name"] for p in page["items"]] == ["B", "C"]
    assert page["total"] == 3
    assert (await alice.client.get(f"{base}/projects?limit=500")).status_code == 422
    assert (await alice.client.post(f"{base}/projects", json={"name": "  "})).status_code == 422
    too_many_steps = {"title": "T", "steps": [{"action": "x"}] * 101}
    project_id = page["items"][0]["id"]
    response = await alice.client.post(
        f"{base}/projects/{project_id}/test-cases", json=too_many_steps
    )
    assert response.status_code == 422


async def test_members_share_the_workspace_data(app: FastAPI, alice: Actor) -> None:
    bob = await register_actor(app, "Bob")
    try:
        await alice.client.post(f"{ws(alice)}/members", json={"email": bob.email})
        project_id = await make_project(alice.client, ws(alice))

        seen = await bob.client.get(f"{ws(alice)}/projects/{project_id}")

        assert seen.status_code == 200
    finally:
        await bob.client.aclose()
