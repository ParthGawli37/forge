# ADR 0018: Agent runtime with HTN-lite planning, approval before writes, and an audit log

- Status: Accepted; execution model superseded by ADR 0032 (runs now execute in a background worker)
- Date: 2026-12-05

## Context

PRD acceptance criterion 6: the agent plans and executes an approved task. The mandate forbids
unapproved changes, and the first user is learning QA, so every action must be visible and
explainable. The device lab design (ADR 0017) needs approvals and audit events it can reuse for
privileged local-agent operations.

## Decision

- **Planner (FORGE CORE).** A product registers *tools* (name, description, `writes`) and
  *methods* (a task's decomposition). `Planner.plan(task, params)` checks preconditions and
  returns ordered steps; arguments can reference earlier outputs as `$<step>.<key>`, checked so
  a step never refers forward. One level of decomposition ("HTN-lite"); plans are data.
- **Execution.** Steps run in order. Read-only and compute steps run immediately. Before any
  step whose tool `writes`, the run stops at `awaiting_approval` and an approval request holds
  a preview with the resolved arguments (e.g. the 6 test-case titles). Approve runs the step
  and continues; reject skips the rest. Tool failures fail the run with the plain domain
  message; unexpected errors are logged and reported generically.
- **Who decides.** The person who started the run or a workspace owner; others get 403. Row
  locks make double clicks and concurrent approvers safe (the second gets 409).
- **Tables.** `core_agent_runs`, `core_agent_steps`, and generic `core_approval_requests`
  (`subject_type`, `subject_id`, `preview`, `details`) and `core_audit_events` (`seq` identity
  for order, `actor_id`, `action`, `subject_type`, `subject_id`, `details`). All have
  `workspace_id` and RLS. Audit rows have no update or delete path in code.
- **Transactions.** A write tool flushes only; the runtime commits the tool's writes, the step
  status and its audit events together.
- **TESTFORGE tasks.** `boundary_test_cases` and `pairwise_test_cases`: find project, design
  cases with the M12 techniques, save as drafts after approval.
- **Assistant.** A `StartRun` effect lets a skill start a run ("create boundary test cases for
  Quantity between 1 and 10 in Checkout"); the reply says it is waiting for approval.

## Consequences

- Nothing in FORGE changes data on an agent's initiative without a recorded human decision.
- New capabilities are a tool plus a method; the device lab adds its own subject types.
- Plans are fixed at creation; there is no re-planning after a failure yet.
- Postconditions are checked inside tools (e.g. the project must exist) rather than by a
  separate verification stage.

## Alternatives considered

- **LLM planning (ReAct-style).** Flexible but not deterministic or explainable, and needs a
  provider. Providers (M14) may later *suggest* parameters; the runtime still executes only
  registered tools with approval.
- **A workflow engine (Temporal, Celery).** Durable and scalable, but heavy for runs that
  finish in milliseconds. Revisit when runs call slow external systems.
- **Approve whole plans up front.** Simpler, but the approver would not see generated data
  (the actual cases) before it is written.
