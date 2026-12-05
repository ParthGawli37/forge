"""The assistant over HTTP: context carries across turns and requests, memory persists across
conversations, and conversations are private to their user even inside a shared workspace."""

import pytest
from fastapi import FastAPI

from tests.integration.helpers import Actor, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


async def _conversation(actor: Actor) -> str:
    response = await actor.client.post(f"/api/v1/w/{actor.workspace_id}/conversations")
    assert response.status_code == 201
    return str(response.json()["id"])


async def _say(actor: Actor, conversation_id: str, text: str) -> dict[str, object]:
    response = await actor.client.post(
        f"/api/v1/w/{actor.workspace_id}/conversations/{conversation_id}/messages",
        json={"text": text},
    )
    assert response.status_code == 201, response.text
    reply: dict[str, object] = response.json()["reply"]
    return reply


async def test_multi_turn_slot_filling_survives_between_requests(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    cid = await _conversation(ada)

    asked = await _say(ada, cid, "Remember something")
    assert asked["content"] == "What should I remember?"
    assert asked["intent"] == "remember"

    # A separate HTTP request: the pending question lives in the database, not in memory.
    stored = await _say(ada, cid, "I prefer BDD style test cases")
    assert stored["content"] == "Got it. I'll remember your preference: BDD style test cases."

    recalled = await _say(ada, cid, "what is my preference?")
    assert recalled["content"] == "Your preference is BDD style test cases."

    detail = (await ada.client.get(f"/api/v1/w/{ada.workspace_id}/conversations/{cid}")).json()
    assert detail["title"] == "Remember something"
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"] * 3
    assert "trace" not in detail["messages"][1]
    await ada.client.aclose()


async def test_memory_carries_into_a_new_conversation_and_can_be_forgotten(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    first = await _conversation(ada)
    await _say(ada, first, "Call me Captain")

    second = await _conversation(ada)
    hello = await _say(ada, second, "hello")
    assert hello["content"] == "Hello Captain. Ask me what I can do, or say help."

    prefs = (await ada.client.get(f"/api/v1/w/{ada.workspace_id}/preferences")).json()
    assert prefs == [{"key": "name", "value": "Captain"}]

    confirm = await _say(ada, second, "forget everything")
    assert confirm["content"].endswith("Are you sure?")  # type: ignore[union-attr]
    done = await _say(ada, second, "yes")
    assert done["content"] == "Done. I've forgotten everything."
    assert (await ada.client.get(f"/api/v1/w/{ada.workspace_id}/preferences")).json() == []
    await ada.client.aclose()


async def test_conversations_are_private_inside_a_shared_workspace(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    bob = await register_actor(app, "Bob")
    ws = f"/api/v1/w/{alice.workspace_id}"
    added = await alice.client.post(f"{ws}/members", json={"email": bob.email})
    assert added.status_code == 201, added.text

    cid = await _conversation(alice)
    await _say(alice, cid, "my favourite browser is Firefox")

    assert (await bob.client.get(f"{ws}/conversations")).json() == []
    assert (await bob.client.get(f"{ws}/conversations/{cid}")).status_code == 404
    send = await bob.client.post(f"{ws}/conversations/{cid}/messages", json={"text": "hi"})
    assert send.status_code == 404
    assert (await bob.client.delete(f"{ws}/conversations/{cid}")).status_code == 404
    assert (await bob.client.get(f"{ws}/preferences")).json() == []
    await alice.client.aclose()
    await bob.client.aclose()


async def test_empty_and_oversized_messages_are_rejected(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    cid = await _conversation(ada)
    url = f"/api/v1/w/{ada.workspace_id}/conversations/{cid}/messages"

    assert (await ada.client.post(url, json={"text": ""})).status_code == 422
    assert (await ada.client.post(url, json={"text": "   "})).status_code == 422
    assert (await ada.client.post(url, json={"text": "x" * 4001})).status_code == 422
    await ada.client.aclose()


async def test_deleting_a_conversation_removes_its_messages(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    cid = await _conversation(ada)
    await _say(ada, cid, "hi")
    ws = f"/api/v1/w/{ada.workspace_id}"

    assert (await ada.client.delete(f"{ws}/conversations/{cid}")).status_code == 204
    assert (await ada.client.get(f"{ws}/conversations/{cid}")).status_code == 404
    assert (await ada.client.get(f"{ws}/conversations")).json() == []
    await ada.client.aclose()


async def test_qa_questions_use_entities_slot_filling_and_references(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    ws = f"/api/v1/w/{ada.workspace_id}"
    project = (await ada.client.post(f"{ws}/projects", json={"name": "Checkout"})).json()
    for title, status in [("Pay by card", "ready"), ("Refund", "draft"), ("Coupon", "draft")]:
        created = await ada.client.post(
            f"{ws}/projects/{project['id']}/test-cases", json={"title": title, "status": status}
        )
        assert created.status_code == 201
    cid = await _conversation(ada)

    counted = await _say(ada, cid, "How many test cases does checkout have?")
    assert counted["intent"] == "tf_count_cases"
    assert counted["content"] == "Checkout has 3 test case(s): 2 draft, 1 ready, 0 deprecated."

    # "it" refers to the project in focus from the previous turn.
    listed = await _say(ada, cid, "show me the draft test cases in it")
    assert listed["intent"] == "tf_list_cases"
    assert listed["content"] == (
        "Draft test cases in Checkout (up to 10):\n"
        "- Coupon (draft, medium)\n- Refund (draft, medium)"
    )

    # Missing project: FORGE asks, and the next message fills the slot.
    second = await _conversation(ada)
    asked = await _say(ada, second, "how many ready test cases are there")
    assert asked["content"] == "Which project?"
    answered = await _say(ada, second, "Checkout")
    assert answered["content"] == "Checkout has 1 ready test case(s)."

    projects = await _say(ada, second, "list my projects")
    assert projects["content"] == "This workspace has 1 project(s):\n- Checkout"
    await ada.client.aclose()


async def test_qa_skills_never_see_another_workspaces_projects(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    bob = await register_actor(app, "Bob")
    await alice.client.post(f"/api/v1/w/{alice.workspace_id}/projects", json={"name": "Secret"})
    cid = await _conversation(bob)

    reply = await _say(bob, cid, "list my projects")
    assert "Secret" not in str(reply["content"])
    summary = await _say(bob, cid, "tell me about Secret")
    assert "Secret" not in str(summary["content"]) or "can't find" in str(summary["content"])
    await alice.client.aclose()
    await bob.client.aclose()
