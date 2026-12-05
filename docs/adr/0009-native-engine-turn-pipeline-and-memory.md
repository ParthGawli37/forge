# ADR 0009: Native engine turn pipeline, dialogue frames and memory

- Status: Accepted
- Date: 2026-12-05

## Context

MVP-001 asks for FORGE's own intelligence: a deterministic engine that works with no external
model. PRD FR-02/FR-04 and criterion 3 ask for conversational context and memory. Parth
confirmed (5 Dec 2026) he wants both FORGE's own intelligence and a harness that accepts any
provider key; models stay optional.

## Decision

1. **Pure engine, impure service.** `forge_core.engine.Engine.respond(text, ctx)` is a pure
   function of the message, the dialogue state and the user's preferences. It returns the reply,
   the new state, an explanation `trace`, and *effects* (`SetPreference`, `DeletePreference`).
   `forge_core.conversation.service` loads context, runs the turn, applies effects and stores both
   messages in one transaction, locking the conversation row so turns never interleave.
2. **Skills and packs.** A `Skill` declares its intent, anchored patterns (named groups fill
   slots), required slots, prompts and a `run` method. A `Pack` is a product's list of skills.
   The app composes the engine (`forge_app/assistant/engine.py`); FORGE CORE never imports a pack.
3. **Frame-based dialogue state**, stored as versioned JSON on the conversation: active intent,
   gathered slots, the pending slot, focus entities, turn count. A message answering a pending
   question fills the slot; a full rule match for a different intent interrupts; cancel words
   close the frame. Unknown state versions start fresh.
4. **Memory** is `core_preferences` (workspace, user, key, value), written only through effects.
   Facts are parsed by documented rules ("call me X" → name, "I prefer X" → preference,
   "my K is V" → K). Forgetting everything needs an explicit yes.
5. **Privacy.** Conversations and preferences are private to their user inside a workspace
   (filtered by user id, RLS by workspace). The trace is stored but not returned by the API.
6. **Host contract.** FORGE CORE tables reference `app_workspaces.id` and `app_users.id` by
   name; any host application must provide those tables.

## Consequences

- Each layer is testable alone: 25 engine tests need no database.
- M10 adds entity extraction and a Naive Bayes stage behind `Engine.understand` without
  changing skills; M13's runtime adds tool effects with approvals the same way.
- Replies come from templates, so the engine can only say what a skill was written to say. That
  is intended (MVP-001: no claim of LLM equivalence); open-ended chat goes to a connected model
  in M14.

## Alternatives considered

- Store dialogue state in process memory: lost on restart and wrong with two workers.
- Let skills write to the database: harder to test, and effects could not be reviewed or gated.
