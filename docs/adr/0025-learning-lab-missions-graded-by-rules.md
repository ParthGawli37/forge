# ADR 0025: Learning Lab missions graded by deterministic rules

- Status: Accepted
- Date: 2026-12-05

## Context

FR-08 (QA Learning Lab). The PRD lists it after the MVP criteria. M9 moved it up to M18 because
the first real user is a fresher QA tester. The roadmap asked for a thin slice of about five
missions. The native-intelligence ADR rules out claiming model-like judgement, and BYOK models
are optional, so grading must work with no model connected.

## Decision

- **Missions live in code**, in `testforge/learning/missions.py`. There are six: boundary
  values, equivalence partitions, a bug report, severity and priority, a decision table, and
  reading a Playwright failure. Each one has a scenario, a task, hints, a knowledge-base
  article, structured `data` for the form, and a `form` name. The frontend maps that name to
  one of six answer forms.
- **Answers are structured, not free text.** Each mission validates the answer with a pydantic
  model, so a malformed answer gets a 422 ("Check your answer (...)") and is never graded.
- **Grading uses pure rule functions** (`testforge/learning/grading.py`). Each criterion
  awards points and gives feedback that names what to fix. The score is the percentage of
  points, and a mission is passed at 70 or more. The bug report is the only mission with
  text, and it is checked for structure (numbered steps, expected result differs from actual,
  environment present), not for meaning.
- **Attempts are kept** in `tf_learning_attempts`: workspace-scoped with RLS, per user, with
  answers, score and the criteria. A mission page shows the best attempt.
- **XP:** the first pass of each mission earns 25 XP for that user. The activity dedupe key is
  `mission:{id}:{user_id}`. Failed attempts are recorded on the timeline with 0 XP.
- **Skill levels are evidence-based:** a skill's level is the best score on its missions, with
  a count of passed missions. There is no self-rating and no time-based decay.

## Consequences

- Grading is instant, explainable and identical with or without a model. It can't judge
  nuance in prose. An optional model-written review can be added later, labelled as such and
  never counted in the score.
- Adding a mission means writing code and tests, not entering content in an admin UI. That's
  fine for an MVP with six missions.
- Six missions is one more than the roadmap's "about five". The extra one, reading a
  Playwright failure, ties the Lab to M17.
