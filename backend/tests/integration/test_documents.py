"""Project documents (ADR 0042): upload, versions, passages with citations, keyword search,
download, and the same search for an AI client over the capability API."""

from typing import Any

import pytest
from fastapi import FastAPI

from tests.integration.helpers import Actor, register_actor
from tests.integration.test_actors import _actor_with_token, _bearer

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

SPEC_V1 = b"""# Login
Users sign in with email and password.
After 5 wrong passwords the account is locked for 15 minutes.

# Checkout
Cards are charged once, when the order is placed.
"""
SPEC_V2 = b"""# Login
Users sign in with email and a one-time code.
After 3 wrong codes the account is locked for 30 minutes.
"""


async def _project(owner: Actor) -> tuple[str, str]:
    ws = f"/api/v1/w/{owner.workspace_id}"
    project = await owner.client.post(f"{ws}/projects", json={"name": "Shop"})
    return ws, project.json()["id"]


async def _upload(owner: Actor, ws: str, project_id: str, name: str, data: bytes) -> dict[str, Any]:
    response = await owner.client.post(
        f"{ws}/projects/{project_id}/documents",
        files={"file": (name, data, "text/markdown")},
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_upload_search_and_cite(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    ws, project_id = await _project(alice)

    doc = await _upload(alice, ws, project_id, "login_spec.md", SPEC_V1)

    assert doc["title"] == "login spec"
    assert doc["current"]["format"] == "md" and doc["current"]["passage_count"] == 2
    listed = (await alice.client.get(f"{ws}/projects/{project_id}/documents")).json()
    assert [d["id"] for d in listed] == [doc["id"]]

    hits = (await alice.client.get(f"{ws}/documents/search", params={"q": "account locked"})).json()
    assert [(h["citation"], h["heading"], h["match"]) for h in hits] == [
        ("login spec v1, lines 1-3", "Login", "all")
    ]
    assert "[[locked]]" in hits[0]["snippet"]

    # Words that never appear together fall back to "any word", marked inexact.
    loose = (await alice.client.get(f"{ws}/documents/search", params={"q": "charged zebra"})).json()
    assert [(h["heading"], h["match"]) for h in loose] == [("Checkout", "any")]
    # One joined word falls back to its parts too.
    joined = (
        await alice.client.get(f"{ws}/documents/search", params={"q": "charged_zebra"})
    ).json()
    assert [(h["heading"], h["match"]) for h in joined] == [("Checkout", "any")]
    # Words a chat question would drop ("overview") are still keywords in a document.
    overview = await _upload(alice, ws, project_id, "notes.md", b"# Overview\nRelease notes.\n")
    found = await alice.client.get(f"{ws}/documents/search", params={"q": "overview"})
    assert [h["document_id"] for h in found.json()] == [overview["id"]]
    tokyo = await _upload(alice, ws, project_id, "tokyo.md", "# 東京\nオフィス\n".encode())
    found = await alice.client.get(f"{ws}/documents/search", params={"q": "東京"})
    assert [h["document_id"] for h in found.json()] == [tokyo["id"]]
    empty = await alice.client.get(f"{ws}/documents/search", params={"q": "the"})
    assert empty.json() == []


async def test_new_versions_replace_what_search_sees_and_keep_history(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    ws, project_id = await _project(alice)
    doc = await _upload(alice, ws, project_id, "login.md", SPEC_V1)

    same = await alice.client.post(
        f"{ws}/documents/{doc['id']}/versions", files={"file": ("login.md", SPEC_V1)}
    )
    assert same.status_code == 409
    v2 = await alice.client.post(
        f"{ws}/documents/{doc['id']}/versions",
        files={"file": ("login-v2.md", SPEC_V2)},
        data={"note": "OTP replaces passwords"},
    )
    assert v2.status_code == 201, v2.text
    assert v2.json()["current_version"] == 2

    hits = (await alice.client.get(f"{ws}/documents/search", params={"q": "locked"})).json()
    assert [h["citation"] for h in hits] == ["login v2, lines 1-3"]
    assert "30 minutes" in hits[0]["content"]

    detail = (await alice.client.get(f"{ws}/documents/{doc['id']}")).json()
    assert [(v["number"], v["note"]) for v in detail["versions"]] == [
        (2, "OTP replaces passwords"),
        (1, ""),
    ]
    old = (
        await alice.client.get(f"{ws}/documents/{doc['id']}/passages", params={"version": 1})
    ).json()
    assert old["version"] == 1 and old["total"] == 2
    assert [p["locator"] for p in old["items"]] == ["lines 1-3", "lines 5-6"]
    file = await alice.client.get(f"{ws}/documents/{doc['id']}/versions/1/file")
    assert file.content == SPEC_V1
    assert file.headers["content-disposition"] == "attachment; filename*=UTF-8''login.md"
    missing = await alice.client.get(f"{ws}/documents/{doc['id']}/versions/9/file")
    assert missing.status_code == 404


async def test_titles_are_unique_per_project_and_bad_files_are_refused(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    ws, project_id = await _project(alice)
    first = await _upload(alice, ws, project_id, "login.md", SPEC_V1)
    other = await _upload(alice, ws, project_id, "notes.md", SPEC_V2)

    clash = await alice.client.post(
        f"{ws}/projects/{project_id}/documents", files={"file": ("login.md", SPEC_V2)}
    )
    assert clash.status_code == 409
    renamed = await alice.client.patch(f"{ws}/documents/{other['id']}", json={"title": "login"})
    assert renamed.status_code == 409
    ok = await alice.client.patch(f"{ws}/documents/{first['id']}", json={"title": "Login spec"})
    assert ok.json()["title"] == "Login spec"

    image = await alice.client.post(
        f"{ws}/projects/{project_id}/documents",
        files={"file": ("shot.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00")},
    )
    assert image.status_code == 422
    blank = await alice.client.post(
        f"{ws}/projects/{project_id}/documents", files={"file": ("blank.txt", b"\n \n")}
    )
    assert blank.status_code == 422
    assert "no text" in blank.json()["error"]["message"]
    long_name = "a" * 250 + ".md"
    kept = await _upload(alice, ws, project_id, long_name, b"# Long\nname\n")
    assert kept["current"]["format"] == "md" and len(kept["current"]["filename"]) == 200

    nul_note = await alice.client.post(
        f"{ws}/projects/{project_id}/documents",
        files={"file": ("spec.md", SPEC_V1)},
        data={"note": "bad\x00note"},
    )
    assert nul_note.status_code == 422
    assert "NUL" in nul_note.json()["error"]["message"]
    nul_version = await alice.client.post(
        f"{ws}/documents/{first['id']}/versions",
        files={"file": ("login.md", SPEC_V2)},
        data={"note": "\x00"},
    )
    assert nul_version.status_code == 422
    nul_title = await alice.client.patch(f"{ws}/documents/{first['id']}", json={"title": "a\x00b"})
    assert nul_title.status_code == 422


async def test_delete_removes_versions_and_passages(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    ws, project_id = await _project(alice)
    doc = await _upload(alice, ws, project_id, "login.md", SPEC_V1)

    gone = await alice.client.delete(f"{ws}/documents/{doc['id']}")

    assert gone.status_code == 204
    assert (await alice.client.get(f"{ws}/documents/{doc['id']}")).status_code == 404
    found = await alice.client.get(f"{ws}/documents/search", params={"q": "locked"})
    assert found.json() == []


async def test_ai_client_searches_and_reads_documents_with_citations(app: FastAPI) -> None:
    alice = await register_actor(app, "Alice")
    ws, project_id = await _project(alice)
    doc = await _upload(alice, ws, project_id, "login.md", SPEC_V1)
    _, _, token = await _actor_with_token(alice)
    ext = "/api/ext/v1/capabilities"

    async with _bearer(app, token) as claude:
        listed = (
            await claude.post(f"{ext}/list_documents", json={"project_id": project_id})
        ).json()["result"]
        assert [(d["title"], d["partial"]) for d in listed["documents"]] == [("login", False)]

        found = (
            await claude.post(f"{ext}/search_documents", json={"query": "when is the card charged"})
        ).json()["result"]
        assert found["match"] == "all"
        assert [(r["citation"], r["partial"]) for r in found["results"]] == [
            ("login v1, lines 5-6", False)
        ]

        read = (
            await claude.post(f"{ext}/get_document", json={"document_id": doc["id"], "limit": 1})
        ).json()["result"]
        assert (read["total_passages"], read["partial"]) == (2, False)
        assert [p["citation"] for p in read["passages"]] == ["login v1, lines 1-3"]


async def test_a_workspace_has_a_storage_budget(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    from testforge import document_service

    monkeypatch.setattr(document_service, "MAX_WORKSPACE_BYTES", len(SPEC_V1) + 10)
    alice = await register_actor(app, "Alice")
    ws, project_id = await _project(alice)
    await _upload(alice, ws, project_id, "login.md", SPEC_V1)

    full = await alice.client.post(
        f"{ws}/projects/{project_id}/documents", files={"file": ("more.md", SPEC_V2)}
    )

    assert full.status_code == 422
    assert "1 GB" in full.json()["error"]["message"]
