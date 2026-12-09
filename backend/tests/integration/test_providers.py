"""BYOK providers through the API: owner-managed connections with encrypted keys, connection
checks, trying a prompt, the assistant falling back to the model, and usage.

PRD acceptance criterion 5: connect an external provider. The provider's HTTP API is faked
with httpx.MockTransport, so no real key or network is needed."""

import ipaddress
import json
from collections.abc import Callable

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.providers.network import IpAddress
from forge_core.providers.service import ProviderSettings
from forge_core.secrets import SecretBox, generate_key
from tests.integration.helpers import Actor, register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]
KEY = "sk-test-0123456789abcd"
ENCRYPTION_KEY = generate_key()


def fake_openai(
    calls: list[httpx.Request], *, status: int = 200
) -> Callable[[], httpx.AsyncClient]:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "invalid api key"}})
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "gpt-test"}, {"id": "gpt-big"}]})
        body = json.loads(request.content)
        last = body["messages"][-1]["content"]
        return httpx.Response(
            200,
            json={
                "model": body["model"],
                "choices": [
                    {"message": {"content": f"Model says: {last}"}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 12, "completion_tokens": 4},
            },
        )

    return lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def fake_dns(host: str) -> list[IpAddress]:
    """Every public provider name resolves to a public address; no real DNS in tests."""
    return [ipaddress.ip_address("127.0.0.1" if host == "localhost" else "8.8.8.8")]


def use(app: FastAPI, calls: list[httpx.Request], *, status: int = 200, box: bool = True) -> None:
    app.state.provider_settings = ProviderSettings(
        box=SecretBox.from_config(ENCRYPTION_KEY) if box else None,
        allow_private=True,
        client_factory=fake_openai(calls, status=status),
        resolver=fake_dns,
    )


async def _owner(app: FastAPI) -> tuple[Actor, str]:
    ada = await register_actor(app, "Ada")
    return ada, f"/api/v1/w/{ada.workspace_id}"


async def _post(actor: Actor, ws: str, **body: object) -> httpx.Response:
    return await actor.client.post(f"{ws}/providers", json=body)


async def _connect(ada: Actor, ws: str, **extra: object) -> dict[str, object]:
    body = {"kind": "openai", "label": "GPT", "model": "gpt-test", "api_key": KEY,
            "is_default": True} | extra  # fmt: skip
    made = await ada.client.post(f"{ws}/providers", json=body)
    assert made.status_code == 201, made.text
    data: dict[str, object] = made.json()
    return data


async def test_owner_connects_a_provider_and_the_key_is_never_shown(
    app: FastAPI, db: AsyncSession
) -> None:
    calls: list[httpx.Request] = []
    use(app, calls)
    ada, ws = await _owner(app)
    kinds = {k["id"] for k in (await ada.client.get(f"{ws}/providers/kinds")).json()}
    assert {"anthropic", "openai", "gemini", "groq", "openrouter", "nvidia", "ollama"} <= kinds

    conn = await _connect(ada, ws)
    assert conn["key_hint"] == "…abcd" and conn["has_key"] is True
    assert conn["base_url"] == "https://api.openai.com/v1"
    listing = await ada.client.get(f"{ws}/providers")
    assert KEY not in listing.text and listing.json()["can_manage"] is True
    stored = await db.scalar(text("SELECT encrypted_key FROM core_provider_connections"))
    assert stored and KEY not in stored and stored.startswith("v1:")

    checked = (await ada.client.post(f"{ws}/providers/{conn['id']}/check")).json()
    assert checked["models"] == ["gpt-big", "gpt-test"]
    assert checked["connection"]["last_status"] == "ok"
    assert calls[-1].headers["authorization"] == f"Bearer {KEY}"

    tried = (
        await ada.client.post(f"{ws}/providers/{conn['id']}/try", json={"prompt": "ping"})
    ).json()
    assert tried == {"ok": True, "text": "Model says: ping", "model": "gpt-test",
                     "input_tokens": 12, "output_tokens": 4}  # fmt: skip
    usage = (await ada.client.get(f"{ws}/providers/usage")).json()
    assert usage == [{"provider": "openai", "model": "gpt-test", "calls": 1, "failures": 0,
                      "input_tokens": 12, "output_tokens": 4}]  # fmt: skip


async def test_the_assistant_asks_the_model_only_when_forge_has_no_answer(app: FastAPI) -> None:
    calls: list[httpx.Request] = []
    use(app, calls)
    ada, ws = await _owner(app)
    conversation = (await ada.client.post(f"{ws}/conversations")).json()
    url = f"{ws}/conversations/{conversation['id']}/messages"

    native = (await ada.client.post(url, json={"text": "hello"})).json()["reply"]
    assert native["answered_by"] is None
    unknown = (await ada.client.post(url, json={"text": "what is the capital of peru"})).json()[
        "reply"
    ]
    assert unknown["answered_by"] is None  # no model connected yet: FORGE's own fallback

    await _connect(ada, ws, label="Team GPT")
    reply = (await ada.client.post(url, json={"text": "what is the capital of peru"})).json()[
        "reply"
    ]
    assert reply["content"] == "Model says: what is the capital of peru"
    assert reply["intent"] == "model.answer"
    assert reply["answered_by"] == "Team GPT (gpt-test)"
    sent = json.loads(calls[-1].content)
    assert sent["messages"][0]["role"] == "system" and "FORGE" in sent["messages"][0]["content"]
    assert [m["content"] for m in sent["messages"][1:3]] == ["hello", native["content"]]
    # QA questions FORGE knows still use its own engine
    own = (await ada.client.post(url, json={"text": "hi"})).json()["reply"]
    assert own["answered_by"] is None
    assert len([c for c in calls if c.url.path.endswith("/chat/completions")]) == 1


async def test_a_failing_model_falls_back_to_forge_and_is_logged(app: FastAPI) -> None:
    calls: list[httpx.Request] = []
    use(app, calls)
    ada, ws = await _owner(app)
    conn = await _connect(ada, ws)
    use(app, calls, status=401)
    checked = (await ada.client.post(f"{ws}/providers/{conn['id']}/check")).json()
    assert checked["connection"]["last_status"] == "failed"
    assert "invalid api key" in checked["connection"]["last_error"]
    conversation = (await ada.client.post(f"{ws}/conversations")).json()
    reply = (
        await ada.client.post(
            f"{ws}/conversations/{conversation['id']}/messages",
            json={"text": "translate bonjour to english"},
        )
    ).json()["reply"]
    assert reply["answered_by"] is None
    assert "I also asked the connected model, but it failed" in reply["content"]
    tried = (await ada.client.post(f"{ws}/providers/{conn['id']}/try", json={"prompt": "x"})).json()
    assert tried["ok"] is False and "refused" in tried["text"]
    usage = (await ada.client.get(f"{ws}/providers/usage")).json()
    assert usage[0]["calls"] == 2 and usage[0]["failures"] == 2


async def test_members_use_but_cannot_manage_and_validation(app: FastAPI) -> None:
    calls: list[httpx.Request] = []
    use(app, calls)
    ada, ws = await _owner(app)
    conn = await _connect(ada, ws)
    bo = await register_actor(app, "Bo")
    await ada.client.post(f"{ws}/members", json={"email": bo.email})
    listing = (await bo.client.get(f"{ws}/providers")).json()
    assert listing["can_manage"] is False and len(listing["connections"]) == 1
    assert (await _post(bo, ws, kind="ollama", label="x", model="m")).status_code == 403
    assert (
        await bo.client.patch(f"{ws}/providers/{conn['id']}", json={"label": "y"})
    ).status_code == 403
    assert (await bo.client.delete(f"{ws}/providers/{conn['id']}")).status_code == 403
    assert (await bo.client.post(f"{ws}/providers/{conn['id']}/check")).status_code == 403
    tried = await bo.client.post(f"{ws}/providers/{conn['id']}/try", json={"prompt": "hi"})
    assert tried.json()["ok"] is True

    no_key = await _post(ada, ws, kind="anthropic", label="C", model="claude")
    assert no_key.status_code == 422 and "needs an API key" in no_key.text
    dup = await _post(ada, ws, kind="groq", label="gpt", model="l", api_key="gsk_x")
    assert dup.status_code == 422 and "already has that name" in dup.text
    meta = await _post(
        ada, ws, kind="custom", label="Meta", model="m", base_url="http://169.254.169.254/v1"
    )
    assert meta.status_code == 422
    local = await _post(ada, ws, kind="ollama", label="Local", model="llama3.2", is_default=True)
    assert local.status_code == 201 and local.json()["has_key"] is False
    listing = (await ada.client.get(f"{ws}/providers")).json()["connections"]
    assert [c["label"] for c in listing if c["is_default"]] == ["Local"]  # one default only

    edited = await ada.client.patch(f"{ws}/providers/{conn['id']}", json={"api_key": ""})
    assert edited.status_code == 422  # OpenAI needs a key
    gone = await ada.client.delete(f"{ws}/providers/{conn['id']}")
    assert gone.status_code == 204


async def test_keys_cannot_be_saved_without_an_encryption_key(app: FastAPI) -> None:
    use(app, [], box=False)
    ada, ws = await _owner(app)
    refused = await _post(ada, ws, kind="openai", label="G", model="m", api_key=KEY)
    assert refused.status_code == 422 and "PROVIDER_KEYS_ENCRYPTION_KEY" in refused.text
    assert (await ada.client.get(f"{ws}/providers")).json()["keys_can_be_saved"] is False


def fake_catalogs(calls: list[httpx.Request]) -> Callable[[], httpx.AsyncClient]:
    """Each provider's list-models answer, in the shape its documentation gives."""

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        host, path = request.url.host, request.url.path
        if host == "api.anthropic.com" and path == "/v1/models":
            return httpx.Response(
                200,
                json={"data": [{"id": "claude-sonnet-5-5", "display_name": "Claude Sonnet 5.5"}]},
            )
        if host == "generativelanguage.googleapis.com":
            return httpx.Response(
                200,
                json={"data": [{"id": "models/gemini-2.5-flash"}, {"id": "models/gemini-2.5-pro"}]},
            )
        if host == "integrate.api.nvidia.com" and path == "/v1/models":
            if request.headers.get("authorization") != f"Bearer {KEY}":
                sent = request.headers.get("authorization", "").removeprefix("Bearer ")
                return httpx.Response(401, json={"error": {"message": f"Bad key: {sent}"}})
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "nvidia/llama-3.3-nemotron"},
                        {"id": "meta/llama-3.3-70b-instruct"},
                        {"id": "meta/llama-3.3-70b-instruct"},
                    ]
                },
            )
        if host == "localhost" and path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "llama3.2:latest"}]})
        return httpx.Response(200, json={"data": [{"id": f"{host}-model"}]})

    return lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_the_form_lists_live_models_without_saving_the_key(
    app: FastAPI, db: AsyncSession
) -> None:
    """ADR 0039: pick a provider, enter a key, and the server fetches that provider's models."""
    calls: list[httpx.Request] = []
    use(app, calls)
    app.state.provider_settings = ProviderSettings(
        box=SecretBox.from_config(ENCRYPTION_KEY), allow_private=True,
        client_factory=fake_catalogs(calls), resolver=fake_dns,
    )  # fmt: skip
    ada, ws = await _owner(app)
    url = f"{ws}/providers/models"

    nvidia = (await ada.client.post(url, json={"kind": "nvidia", "api_key": KEY})).json()
    assert nvidia["ok"] is True
    assert [m["id"] for m in nvidia["models"]] == [
        "meta/llama-3.3-70b-instruct",
        "nvidia/llama-3.3-nemotron",
    ]  # sorted, no duplicates
    assert str(calls[-1].url) == "https://integrate.api.nvidia.com/v1/models"
    assert calls[-1].headers["authorization"] == f"Bearer {KEY}"
    # a base URL sent for a fixed-address provider is ignored: no way to aim the key elsewhere
    await ada.client.post(url, json={"kind": "nvidia", "api_key": KEY,
                                     "base_url": "https://evil.example/v1"})  # fmt: skip
    assert calls[-1].url.host == "integrate.api.nvidia.com"

    claude = (await ada.client.post(url, json={"kind": "anthropic", "api_key": KEY})).json()
    assert claude["models"] == [{"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5"}]
    assert calls[-1].url.params["limit"] == "1000" and calls[-1].headers["x-api-key"] == KEY
    gemini = (await ada.client.post(url, json={"kind": "gemini", "api_key": KEY})).json()
    assert [m["id"] for m in gemini["models"]] == ["gemini-2.5-flash", "gemini-2.5-pro"]
    for kind in ("openai", "groq", "openrouter"):
        listed = (await ada.client.post(url, json={"kind": kind, "api_key": KEY})).json()
        assert listed["ok"] is True and len(listed["models"]) == 1, kind
    ollama = (await ada.client.post(url, json={"kind": "ollama"})).json()  # no key needed
    assert ollama["models"] == [{"id": "llama3.2:latest", "label": "llama3.2:latest"}]

    wrong = (await ada.client.post(url, json={"kind": "nvidia", "api_key": "nvapi-wrong"})).json()
    assert wrong["ok"] is False and wrong["models"] == [] and "key was refused" in wrong["error"]
    no_key = await ada.client.post(url, json={"kind": "groq"})
    assert no_key.status_code == 422 and "needs an API key" in no_key.text
    meta = await ada.client.post(url, json={"kind": "custom",
                                            "base_url": "http://169.254.169.254/v1"})  # fmt: skip
    assert meta.status_code == 422
    assert await db.scalar(text("SELECT count(*) FROM core_provider_connections")) == 0
    saved = await _connect(ada, ws, kind="gemini", label="G", model="models/gemini-2.5-pro")
    assert saved["model"] == "gemini-2.5-pro"  # stored as the chat endpoint expects

    bo = await register_actor(app, "Bo")
    await ada.client.post(f"{ws}/members", json={"email": bo.email})
    assert (await bo.client.post(url, json={"kind": "ollama"})).status_code == 403


async def test_a_refusal_never_echoes_the_key(app: FastAPI) -> None:
    calls: list[httpx.Request] = []
    app.state.provider_settings = ProviderSettings(
        box=SecretBox.from_config(ENCRYPTION_KEY), allow_private=True,
        client_factory=fake_catalogs(calls), resolver=fake_dns,
    )  # fmt: skip
    ada, ws = await _owner(app)
    leaky = KEY + "-x" * 200  # echoed past the 300-character cut, as a careless provider might
    got = (await ada.client.post(f"{ws}/providers/models",
                                 json={"kind": "nvidia", "api_key": leaky})).json()  # fmt: skip
    assert got["ok"] is False and leaky not in got["error"] and "[key]" in got["error"]
    lan = await ada.client.post(f"{ws}/providers/models", json={
        "kind": "custom", "base_url": "http://10.0.0.5/v1", "api_key": KEY})  # fmt: skip
    assert lan.status_code == 422 and "https" in lan.text  # keys never cross a network in clear
    keyless = await ada.client.post(f"{ws}/providers/models", json={"kind": "ollama"})
    assert keyless.json()["ok"] is True
