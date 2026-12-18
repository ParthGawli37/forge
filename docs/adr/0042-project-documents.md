# ADR 0042: Project documents with versions, cited passages and keyword search

Status: Accepted (18 Dec 2026, MVP step 3 of the Forge vision plan)

## Context

Forge is meant to be the shared memory people, AI clients and agents work from. The first
piece of that memory is a project's own documents (requirements, specs, notes). Answers drawn
from them must say where they came from, and an older version must stay readable.

## Decision

- Three workspace-owned tables with RLS: `tf_documents` (title unique per project, current
  version number), `tf_document_versions` (the file kept byte for byte, its format, size,
  SHA-256, note, uploader person or AI actor) and `tf_document_passages` (text with a generated,
  weighted `tsvector` and a GIN index).
- `testforge.documents.extract`: pure functions read txt, md, csv, xlsx, docx and pdf into
  places (page, sheet, or the whole file) of numbered lines, paragraphs or rows, then group
  neighbours into passages of up to 1,500 characters that never cross a heading or a place.
  Each passage records a locator ("page 3, lines 4-18", "sheet Login, rows 2-40"). Zip bombs are
  refused before parsing; at most 10 MB and 2 million characters per file. The chat's document
  reader now uses the same module.
- A new upload of an existing document becomes version n+1 (an identical file is refused).
  Search covers the current version only; earlier versions stay readable and downloadable.
- Search is Postgres full-text search: every topic word first, then any word (marked inexact).
  Each hit carries a citation: "title vN, locator". No embeddings yet (step 6 adds local
  TF-IDF/LSA ranking, still with no model API keys).
- Capabilities `list_documents`, `search_documents` and `get_document` (reads) are served over
  MCP and REST, so Claude or Sentinel can quote and cite them.
- Deleting a document (every version) is for the person who added it or an Owner.

## Consequences

- Scanned PDFs have no text layer; the upload is refused with a hint (OCR is not included).
- Files live in Postgres like defect evidence. Fine at this size; object storage can come later.
- Writes by AI actors (uploading a document) wait for the approvals inbox in step 5.
