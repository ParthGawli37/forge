# ADR 0013: Deterministic test-design techniques as pure TESTFORGE functions

- Status: Accepted
- Date: 2026-12-05

## Context

MVP ADR-001 defines FORGE's native intelligence as real QA reasoning rather than generated
text. The roadmap's M12 asks for boundary values, equivalence partitions, pairwise
combinations, decision tables and risk scoring. These must be usable from the assistant, from
the UI, and later from the agent runtime (M13) when it plans test-design steps.

## Decision

- The techniques live in `testforge/techniques/` as pure functions with exact outputs and no
  I/O: `boundary_values`, `partitions`, `pairwise` (+ `uncovered_pairs` to verify),
  `decision_table`, `score_risk`. Numbers use `Decimal`, so 0.01 steps stay exact.
- Pairwise uses an IPOG-style greedy algorithm (horizontal then vertical growth), with fixed
  tie-breaking so the same input always yields the same rows. Inputs are capped at 12
  parameters x 12 values; decision tables at 6 conditions (64 rules).
- Rule violations raise `TechniqueError`, a FORGE CORE `InvalidError`, so HTTP returns 422 with
  a plain message and the assistant repeats the message.
- The assistant gets five skills (`tf_boundary_values`, `tf_partitions`, `tf_pairwise`,
  `tf_decision_table`, `tf_risk`). Each has an anchored rule for exact phrasing plus classifier
  training. BVA infers the step from the inputs' precision (1 for 1..100, 0.01 for 0.50..9.99).
- `POST /api/v1/techniques/*` exposes the same functions to signed-in users; nothing is stored.
  A minimal Test design page uses them.

## Consequences

- The agent runtime can call these as tools with predictable results, and tests check exact
  values.
- Greedy pairwise is not always minimal (10 rows for 3^4, where 9 is optimal); good enough
  and explainable.
- Roadmap scope moves: defect triage goes to M16, where defects exist. A general rule engine is
  not built separately; the engine's decision policy and trace (ADR 0010) and the M13 planner's
  preconditions cover the need. Recorded in the roadmap.

## Alternatives considered

- **Third-party pairwise libraries (allpairspy, PICT).** Extra dependency or a native binary;
  the algorithm is short and worth understanding for a QA learner.
- **Asking an LLM to design tests.** Not deterministic, not verifiable, and breaks "works with
  no external API".
