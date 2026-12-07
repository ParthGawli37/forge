# ADR 0033: Autonomy levels and tool effects, enforced by the runtime

- Status: Accepted
- Date: 2026-12-07

## Context

The product direction brief asks for three autonomy levels (Assist, Supervised, Autonomous)
and says that "permissions must be enforced by application services, not merely instructed
through model prompts". Phase P1 of the approved audit plan (M27) delivers it. Until now every
tool had a boolean `writes`, and every write waited for its own approval (ADR 0018): safe, but
a plan with several drafts asked several times, and there was no way to say "FORGE may save
drafts on its own here" or "this step is final and must always ask".

## Decision

1. **Each tool declares an `effect`**: `read` (changes nothing), `write_reversible` (creates or
   changes something a person can undo, such as drafts), `write_final` (hard to undo: closing,
   deleting, sending) or `external` (reaches outside FORGE: a model, a website, a local agent).
   Steps store the effect when the run is planned; `writes` stays for old readers and equals
   `effect != "read"`.
2. **A pure policy** (`forge_core/runtime/policy.py`) decides from effect and autonomy:

   | Effect | Assist | Supervised | Autonomous |
   | --- | --- | --- | --- |
   | read | runs | runs | runs |
   | write_reversible | asks, one step at a time | asks once for all of them | runs, audited |
   | external | asks | asks | runs, audited |
   | write_final | asks | asks | asks |

   Nothing final ever runs without a person. Under Supervised, one approval covers the first
   reversible write and every later pending reversible write whose arguments are already
   known, so the preview still shows exactly what each will do; a step whose arguments depend
   on a step not yet run asks on its own later.
3. **The runtime enforces it** in `execute_run`, in the worker, at each step boundary. No
   prompt, planner or client decides. A non-read step that runs without approval writes a
   `step.auto_approved` audit event with its effect and the run's autonomy.
4. **Per run, capped per workspace.** A run's `autonomy` is fixed when it starts (default
   `supervised`). `app_workspaces.max_autonomy` (default `supervised`) is the cap; only an
   Owner changes it (`PATCH /w/{id}`). Asking for more than the cap is 403, an unknown level
   422. The assistant starts runs at Supervised, or at the cap if that is lower.
5. **Migration is conservative.** Existing runs become `assist`, which is exactly the
   behaviour they started under; existing steps get `write_reversible` if they wrote,
   otherwise `read`.

## Consequences

- Owners can let FORGE save drafts unattended, and every such save is in the audit trail.
- New tools must choose an effect. Choosing `read` for a tool that writes would bypass
  approval: the effect is reviewed with the tool, like any permission. Unknown stored effects
  are treated as `write_final` and unknown autonomy as `assist`.
- Fixed in passing: a run's claim counter (`attempts`) now resets whenever the worker lets go
  of a run normally or a step succeeds. Before, a run approved several times could hit the
  "stopped the worker several times" give-up although nothing had crashed.
- Not done here (recorded as debt): per-run time and cost limits, and per-tool overrides of
  the cap. They matter once slow or paid tools (model calls, the device lab) exist.
