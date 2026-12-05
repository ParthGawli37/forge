# ADR 0016: Persistent UX principles, and achievements derived from real work

- Status: Accepted
- Date: 2026-12-05

## Context

Parth set a persistent UX principle (5 Dec 2026): TESTFORGE must be exceptionally easy,
engaging and enjoyable, not a conventional enterprise QA dashboard. It should combine
professional testing, a futuristic identity, intuitive navigation, interactive visualisation,
gamification (missions, XP, levels, achievements, streaks), context-aware help and satisfying
feedback, without sacrificing usability, accessibility, accuracy or credibility.

## Decision

1. The principle is recorded in [`docs/UX_PRINCIPLES.md`](../UX_PRINCIPLES.md) with guard rails
   and a checklist for UI pull requests, and is referenced from CLAUDE.md, the roadmap and the
   ADR index so every thread applies it.
2. **Achievements** complete the progression set (missions, XP, levels and streaks already
   exist, ADR 0013). Eight badges are pure functions of workspace numbers (`achievements.ts`):
   first project, first case, 5 and 25 ready cases, every step proven, every high-risk case
   ready, 3- and 7-day streaks. They reward quality and readiness, not volume.
3. A newly earned badge is celebrated once (toast and confetti, reduced-motion aware); the set
   of seen badges is kept per user in `localStorage`. Locked badges show what earns them, in
   muted colour rather than reduced opacity, so text keeps AA contrast.

## Consequences

- XP, levels and achievements are computed in the browser from data the user can already read.
  They cannot be "faked" into the database, but a user could edit local storage to re-trigger
  a celebration. When progression needs to be shared or trusted (team leaderboards), it moves
  to a server endpoint built on `core_audit_events` (TECHNICAL_DEBT).
