"""Model connections are switched off by default: the Models API answers 404, chat
points to AI actors instead of calling a model, and the assistant never falls back to a model,
even when a connection was saved while the switch was on."""

import httpx
import pytest
from fastapi import FastAPI

from forge_app.settings import Settings
from tests.integration.test_providers import _connect, _owner, use

pytestmark = [pytest.mark.anyio, pytest.mark.integration]


def switch(app: FastAPI, *, on: bool) -> None:
    settings: Settings = app.state.settings
    app.state.settings = settings.model_copy(update={"model_providers_enabled": on})


def test_the_default_is_off() -> None:
    assert Settings(environment="test").model_providers_enabled is False  # type: ignore[call-arg]


async def test_models_switched_off_hides_the_api_and_never_calls_a_model(app: FastAPI) -> None:
    calls: list[httpx.Request] = []
    use(app, calls)
    ada, ws = await _owner(app)
    await _connect(ada, ws)  # saved while the switch was on
    switch(app, on=False)

    methods = (await ada.client.get("/api/v1/auth/methods")).json()
    assert methods["models"] is False
    for path in ("/providers", "/providers/kinds", "/providers/usage"):
        missing = await ada.client.get(f"{ws}{path}")
        assert missing.status_code == 404, path
    made = await ada.client.post(
        f"{ws}/providers", json={"kind": "ollama", "label": "x", "model": "m"}
    )
    assert made.status_code == 404

    chat = (
        await ada.client.post(f"{ws}/chat", json={"messages": [{"role": "user", "content": "hi"}]})
    ).json()
    assert chat["error"] == "models_off" and "AI actors" in chat["text"]

    conversation = (await ada.client.post(f"{ws}/conversations")).json()
    url = f"{ws}/conversations/{conversation['id']}/messages"
    reply = (await ada.client.post(url, json={"text": "what is the capital of peru"})).json()
    assert reply["reply"]["answered_by"] is None
    assert calls == []

    switch(app, on=True)
    assert (await ada.client.get("/api/v1/auth/methods")).json()["models"] is True
    assert (await ada.client.get(f"{ws}/providers")).status_code == 200
