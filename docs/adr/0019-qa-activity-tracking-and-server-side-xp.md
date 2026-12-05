# ADR 0019: QA activity tracking with server-side XP, streaks and achievements

- Status: Accepted
- Date: 2026-12-05

## Context

Parth asked for "a module for tracking QA activities" (5 Dec 2026). The persistent UX principle
asks for missions, XP, levels, achievements and streaks without sacrificing accuracy or
credibility. The control-center dashboard (M10c, PR 15/20) computed XP in the browser from the
current suite, so XP could drop when a case was deleted and could be faked from the console.
The redesign thread asked for `GET /w/{id}/progress` so the dashboard can read real numbers.

## Decision

- **FORGE CORE owns activity** (`forge_core/activity`): `core_activity_events` (who, what kind,
  title, subject, project as `scope_id`, `xp`, optional `dedupe_key`, `occurred_at`) and
  `core_time_entries` (optional manual log: day, minutes 1–1440, category, note, project). Both
  are workspace-owned with RLS. Products call `record(...)`; FORGE CORE stores, sums and
  summarises. The level, rank and streak maths is pure and product-independent.
- **Recorded in the same transaction as the work.** `record` never commits, so the timeline
  cannot claim work that was rolled back, and needs no outbox.
- **One-off rewards are idempotent.** A unique `(workspace_id, dedupe_key)` with
  `ON CONFLICT DO NOTHING` means "first marked ready" pays once even if a case goes draft →
  ready → draft → ready, and a repeated approval can't double-pay.
- **XP rules** (agreed with the redesign thread): project created 20, case created 10, case
  first marked ready 30, complete-case bonus 5 (first time every step has an expected result),
  agent run succeeded 20 (to the person who started it), approval approved 5 (to the approver).
  Edits are logged with 0 XP. Cases drafted by an agent run earn no per-case XP; the run's 20
  covers them, so a single approval can't mint hundreds of points. XP is never taken away.
- **Level** = floor(sqrt(xp / 50)) + 1; ranks in pairs of levels from Bug Spotter to QA Legend.
- **Streak** = consecutive local days (in the caller's IANA time zone, `?tz=`) with an activity
  event or time entry, counted back from today, or from yesterday if today has nothing yet.
  Merely opening FORGE does not count: a streak means work was done.
- **Achievements** are TESTFORGE rules over workspace suite stats (same ids as the dashboard's
  `achievements.ts`), plus streaks per person. Each has `current`/`target` for "3 of 5" hints.
- **Visibility.** Members read the workspace timeline and summaries (filter by person and
  project). Time entries are listed and deleted only by their author; others get 404.

## Consequences

- XP survives deletes and matches across devices; the dashboard can drop its client-side XP.
- Existing workspaces start at 0 XP (no backfill); acceptable for a pre-release product.
- Suite stats load all case rows of a workspace to evaluate step completeness; fine for
  thousands of cases, logged as technical debt.
- Activity events are a second, user-facing log next to the append-only audit log (ADR 0018).
  The audit log is for accountability; activity is for people and may be summarised or pruned
  later.
