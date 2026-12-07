# ADR 0032: Agent runs execute in a background worker with pause, cancel and live progress

- Status: Accepted
- Date: 2026-12-07

## Context

Parth approved phase P1 of the product audit (`docs/design/product-audit-2026-12.md`) on
7 Dec 2026. Missions must survive a page reload, be paused, resumed and cancelled, and show
what FORGE is doing while it works. Until now an agent run executed inside the HTTP request
that started or approved it (ADR 0018), with no pause or cancel and nothing to watch: a known
debt that was acceptable while every tool took milliseconds. Every later phase (the workspace
composer, Claude Assisted results, document regeneration, slow tools such as a local agent)
needs runs that do not depend on one request.

Constraints: one Postgres, no new infrastructure (budget and the "no microservices without a
concrete need" rule), row-level security on every workspace table, the API connecting as a
non-owner role, and FORGE CORE staying free of web frameworks.

## Decision

1. **Postgres is the queue.** Starting a run plans it and stores it as `queued`; the request
   returns at once (201, status `queued`). Approving queues it again. Nothing executes in a
   request any more.
2. **Claiming with a lease.** A worker calls `core_claim_agent_runs(lease, batch)`, a
   `SECURITY DEFINER` function owned by the migration role. It moves queued runs (and running
   runs whose lease ran out) to `running` with `lease_until = now() + lease` and
   `attempts + 1`, using `FOR UPDATE SKIP LOCKED`, and returns only `(workspace_id, run_id)`.
   The worker then opens a session scoped to that workspace (RLS applies as for any request)
   and executes the run. This is the only cross-workspace read, and it is limited to ids.
3. **One transaction per step.** Each step locks the run row, checks for a pause or cancel
   request, renews the lease, runs the tool inside a savepoint (a failing tool leaves none of
   its writes), records the step and audit event, and commits. A crash loses at most the step in
   flight, whose writes roll back with it; the expired lease returns the run to a worker. After
   three claims (`MAX_ATTEMPTS`) a run that keeps killing its worker is failed with a plain
   message.
4. **Approval is durable.** A write step runs only if an approved approval request exists for
   it, read from the database, not passed through a function argument.
5. **Control.** `POST /runs/{id}/pause|resume|cancel|retry`. A queued run pauses or cancels at
   once; a running run gets a `control` request that the worker honours between steps, never in
   the middle of one. Cancelling withdraws a pending approval (new approval status
   `withdrawn`). Retry queues a failed run from its failed step. Same permission as approving:
   the person who started the run or a workspace Owner.
6. **Live progress with Server-Sent Events**, not WebSockets (a departure from the SAD's
   "WebSockets"): `GET /runs/{id}/events` streams `audit` events from the existing audit log
   (with `id: <seq>` so the browser's `EventSource` resumes with `Last-Event-ID`) and a `run`
   event when status or current activity changes. The stream ends when the run no longer needs a
   worker or after two minutes. The page treats events as "something changed" and refetches the
   run, so the run API stays the one source of truth; polling every three seconds is the
   fallback.
7. **Where the worker runs.** An asyncio task in each API process, started in the app
   lifespan (`RUN_WORKER_ENABLED`, on by default), woken immediately after a run is queued and
   polling every two seconds otherwise. `SKIP LOCKED` and leases make several processes safe;
   running it as a separate process later needs only a small entry point.
8. **Names.** The API keeps "runs" for now; the user-facing rename to "missions" belongs to the
   P2 workspace work, so it happens once, with the UI.

## Consequences

- Starting or approving a run answers immediately; the page shows "Queued", then live
  progress ("Design boundary-value test cases (step 2 of 3)"), and the user can leave and come
  back.
- The assistant can no longer report a run's outcome in the same reply ("there is no project
  called Atlantis"); it says the run started and where to follow it. The P2 composer will show
  live mission cards instead.
- Tests drive the worker explicitly (`drain_runs`); the background task is off in tests
  because integration tests share one connection per test.
- A pause or cancel request waits for the current step's row lock, which is at most one step.
  Fine for millisecond tools; long-running tools (local agent, model calls) will need to check
  the request themselves or run outside the row lock.
- Each open event stream polls the database every half second with a short session. Fine for a
  handful of watchers; at scale, switch to `LISTEN/NOTIFY` (recorded in TECHNICAL_DEBT).
- `core_claim_agent_runs` is executable by `PUBLIC` (the default for functions) because the
  migration cannot know the runtime role's name. Only the owner and runtime roles exist in the
  database; the function returns ids only. Recorded in TECHNICAL_DEBT.

## Alternatives considered

- **A broker (Redis with arq, Celery, RabbitMQ).** More infrastructure, cost and failure modes
  for a queue that sees a few runs a minute; Postgres already gives locking and durability.
- **A separate `core_jobs` table.** A second state machine beside the run's own status; the
  run row already is the job.
- **Claiming as the runtime role without a function.** RLS hides other workspaces' rows, so the
  worker could not find them; a `BYPASSRLS` worker role would see everything, not just ids.
- **Keeping inline execution with a time budget ("fast path").** Two execution paths to test
  and reason about, and still a request tied to the work.
- **WebSockets.** Two-way, but nothing needs to flow from the browser on the same channel;
  SSE works through Caddy and the Vite proxy unchanged, reconnects by itself and carries
  cookies without extra code.
