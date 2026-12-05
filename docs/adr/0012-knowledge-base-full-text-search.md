# ADR 0012: Knowledge base on Postgres full-text search, with aliases and citations

- Status: Accepted
- Date: 2026-12-05

## Context

PRD acceptance criterion 4 asks FORGE to retrieve relevant QA knowledge. MVP ADR-001 says the
native engine answers from curated content by retrieval, never by generating text, and the
first user is a fresher QA tester who needs trustworthy explanations. We need storage, search,
an assistant skill and a page, with no paid services and no external model.

## Decision

- **Content.** Original Markdown articles live in the TESTFORGE pack
  (`backend/src/testforge/knowledge/articles/*.md`) with front matter: `title`, `tags`,
  `aliases`. FORGE CORE (`forge_core.knowledge`) parses, stores and searches them, and knows
  nothing about QA. An alias belongs to exactly one article (checked at load).
- **Storage.** `core_kb_articles` (slug, pack, title, tags, aliases, body, content hash) and
  `core_kb_chunks` (one per `##` section) with a generated, weighted `tsvector`
  (title/tags/aliases A, heading B, body C) and a GIN index. The tables are global reference
  content: no `workspace_id`, no RLS. Nothing private may be stored in them.
- **Sync.** At startup the app upserts the pack's articles by slug, skipping unchanged content
  hashes and deleting removed articles, under a transaction-level advisory lock. A database
  outage at startup is logged and skipped, so the app still starts and health reports it.
  Malformed articles fail at startup, before serving.
- **Search.** (1) Alias lookup: the longest alias named in the question ranks its article
  first. (2) Full text, AND of the topic words after removing question phrasing ("explain",
  "difference between"). (3) If nothing matches, OR of only the *rare* query words (in at most
  20% of chunks), so a generic word like "test" never produces noise; results are marked
  inexact. Ranking is `ts_rank_cd`; snippets come from `ts_headline` with plain-text `[[ ]]`
  markers that the UI turns into `<mark>` safely.
- **Assistant.** The `ask_knowledge` skill (FORGE CORE) quotes the best section, cites the
  article and section, lists related articles, and says plainly when nothing matches. The
  engine now passes the user's words to every skill as the `_text` slot. Article titles and
  aliases become a `topic` entity vocabulary, so "what is {topic}" is learned once.
- **API.** `GET /api/v1/knowledge/articles`, `/articles/{slug}`, `/search?q=`. Signed-in
  users only; no workspace in the path because the content is global.
- **Quality gate.** `tests/eval/knowledge.jsonl` (40 questions) must find the expected article
  in the top 3 at least 90% of the time.

## Consequences

- No new infrastructure: Postgres does indexing, stemming, ranking and snippets.
- Lexical search misses synonyms that are not aliases. Aliases are the cheap fix; embeddings
  are the later one (deferred until an optional provider or a local model is configured).
- The runtime role can write the global tables (default privileges). Acceptable for one app;
  revisit if a second service shares the database.
- Workspace-private articles would need a `workspace_id` column and RLS; out of scope now.

## Alternatives considered

- **Embeddings / vector search (pgvector).** Better recall on paraphrases, but needs a model
  to embed queries at runtime, which breaks "works with no external API" or adds a heavy local
  model. Deferred.
- **BM25 in Python (in-memory).** Simple, but duplicates what Postgres already does and
  forgets the index on restart; no snippets.
- **A search service (Meilisearch, OpenSearch).** Another server to run and pay for; overkill
  for tens or hundreds of articles.
