# ADR 0010: Native understanding: entities, rules, Naive Bayes and a decision policy

- Status: Accepted
- Date: 2026-12-05

## Context

MVP-001 requires FORGE to understand QA requests without a model, with a confidence threshold,
clarifying questions and an evaluation gate in CI. PRD criterion 2 (native engine) depends on it.

## Decision

1. **Entities first.** Generic patterns (quoted text, UUIDs, numeric ranges, numbers) plus
   vocabularies: fixed ones declared by skills (statuses, priorities) and per-turn ones from the
   host (the workspace's project names). Longest match wins; spans never overlap.
2. **Rules second.** Anchored skill patterns give confidence 1.0 and may interrupt a pending
   question.
3. **Naive Bayes third**, written by hand (multinomial, Laplace smoothing, log space, normalised
   posteriors), trained at startup on each skill's `training` sentences. Entities are replaced by
   `{type}` placeholders before classification (delexicalisation). Features: stemmed words,
   bigrams and concept tokens from a small lexicon (e.g. erase/wipe/delete → `#delete`).
4. **Decision policy:** out of scope if under 50% of words were seen in training; act if the top
   intent has p ≥ 0.5 and is at least 2× the runner-up; ask "did you mean 1 or 2?" if p ≥ 0.3;
   otherwise fall back. The clarification is a dialogue frame, answered by "1", "2", "first"...
5. **References:** a missing required slot is filled from the dialogue focus when the message
   says "it", "that", "this"... (focus is set by skills, e.g. the last project discussed).
6. **TESTFORGE pack**: list projects, count cases, list cases, project summary, through a
   read-only `TestforgeReader` port scoped to the workspace. Skills cannot write.
7. **Eval gate:** `tests/eval/intents.jsonl` (80 held-out sentences, every intent plus out of
   scope) must score ≥ 90%. A test fails if an eval sentence appears in training.

## Consequences

- 95% on the held-out set at merge. The set was used while improving training data and the
  lexicon, so it is not fully blind; new sentences should be added before each tuning round.
- Adding a skill means adding training sentences and eval sentences, or the coverage test fails.
- The engine is async because pack skills read data.

## Alternatives considered

- scikit-learn: a heavy dependency for ~100 lines of transparent code.
- A small embedding model: better recall, but breaks "no model required" and is harder to explain.
