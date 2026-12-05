"""Knowledge base against real Postgres: sync, full-text search, the HTTP API, the assistant,
and the retrieval quality gate."""

import json
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.knowledge.search import SqlKnowledgeSearcher
from forge_core.knowledge.sync import sync_pack
from testforge import knowledge
from tests.integration.conftest import make_client
from tests.integration.helpers import register_actor

pytestmark = [pytest.mark.anyio, pytest.mark.integration]

EVAL_SET = Path(__file__).parents[1] / "eval" / "knowledge.jsonl"
TOP_3_THRESHOLD = 0.90


async def test_startup_sync_is_idempotent_and_tracks_changes(db: AsyncSession) -> None:
    articles = list(knowledge.articles())
    # The app's startup already synced; a second run changes nothing.
    assert (await sync_pack(db, knowledge.PACK, articles)).unchanged == len(articles)

    first, *rest = articles
    edited = replace(first, title=first.title + " (edited)")
    report = await sync_pack(db, knowledge.PACK, [edited, *rest[1:]])
    assert (report.created, report.updated, report.deleted) == (0, 1, 1)
    titles = {a.title for a in await SqlKnowledgeSearcher(db).articles()}
    assert edited.title in titles and rest[0].title not in titles


async def test_retrieval_quality_gate(db: AsyncSession) -> None:
    rows = [json.loads(line) for line in EVAL_SET.read_text().splitlines() if line.strip()]
    searcher = SqlKnowledgeSearcher(db)
    misses = []
    for row in rows:
        slugs = [h.slug for h in await searcher.search(row["question"], limit=3)]
        if row["slug"] not in slugs:
            misses.append((row["question"], row["slug"], slugs))
    score = 1 - len(misses) / len(rows)
    print(f"knowledge top-3 {score:.1%} ({len(rows) - len(misses)}/{len(rows)})", misses)
    assert score >= TOP_3_THRESHOLD, misses


async def test_unknown_topics_return_nothing_rather_than_noise(db: AsyncSession) -> None:
    searcher = SqlKnowledgeSearcher(db)
    assert await searcher.search("what is mutation testing") == []
    assert await searcher.search("explain") == []
    # "test" appears in nearly every article, so alone it is not evidence of a match.
    assert await searcher.search("zebra test") == []


async def test_knowledge_api_requires_sign_in(app: FastAPI) -> None:
    async with make_client(app) as anonymous:
        for path in ("/articles", "/articles/flaky-tests", "/search?q=flaky"):
            response = await anonymous.get(f"/api/v1/knowledge{path}")
            assert response.status_code == 401, path


async def test_knowledge_api_lists_reads_and_searches(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    client: httpx.AsyncClient = ada.client

    listing = (await client.get("/api/v1/knowledge/articles")).json()
    assert len(listing) == len(knowledge.articles())
    assert {"slug", "title", "tags"} == set(listing[0])

    article = (await client.get("/api/v1/knowledge/articles/flaky-tests")).json()
    assert article["title"] == "Flaky tests"
    assert "## " in article["body"]

    assert (await client.get("/api/v1/knowledge/articles/nope")).status_code == 404
    assert (await client.get("/api/v1/knowledge/articles/Bad_Slug")).status_code == 422
    assert (await client.get("/api/v1/knowledge/search?q=")).status_code == 422
    too_long = "x" * 301
    assert (await client.get(f"/api/v1/knowledge/search?q={too_long}")).status_code == 422

    hits = (await client.get("/api/v1/knowledge/search", params={"q": "what is bva"})).json()
    assert hits[0]["slug"] == "boundary-value-analysis"
    assert hits[0]["match"] == "alias"
    hits = (await client.get("/api/v1/knowledge/search", params={"q": "decision tables"})).json()
    assert hits[0]["slug"] == "decision-table-testing"
    assert "[[" in hits[0]["snippet"]  # matched words are marked for highlighting
    await client.aclose()


async def test_assistant_answers_from_the_knowledge_base_with_a_citation(app: FastAPI) -> None:
    ada = await register_actor(app, "Ada")
    base = f"/api/v1/w/{ada.workspace_id}/conversations"
    cid = (await ada.client.post(base)).json()["id"]

    async def say(text: str) -> dict[str, object]:
        response = await ada.client.post(f"{base}/{cid}/messages", json={"text": text})
        assert response.status_code == 201, response.text
        reply: dict[str, object] = response.json()["reply"]
        return reply

    answer = await say("What is boundary value analysis?")
    assert answer["intent"] == "ask_knowledge"
    content = str(answer["content"])
    assert content.startswith("Boundary value analysis")
    assert 'Source: "Boundary value analysis"' in content

    unknown = await say("explain mutation testing")
    assert str(unknown["content"]).startswith("I couldn't find that in the Knowledge base")
    await ada.client.aclose()
