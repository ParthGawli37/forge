# TESTFORGE UX principles

Set by Parth on 5 Dec 2026 as a **persistent principle for all UI work**. Every PR that changes
the interface is checked against this page.

## The objective

Make TESTFORGE exceptionally easy to use, engaging and enjoyable. It must **not** become another
conventional enterprise QA dashboard.

## What the experience combines

1. **Professional testing capability.** Real test design, execution, defects and evidence, good
   enough for experienced QA engineers on real projects.
2. **A futuristic visual identity.** The control-center theme and HUD mode (ADR 0013, 0014).
3. **Intuitive navigation.** Few top-level destinations, Ctrl/⌘+K to jump anywhere, radial
   quick actions, and no dead ends.
4. **Interactive data visualisation.** Charts are generated from the user's data and say
   something about quality (risk, coverage, readiness, design quality), not decoration.
5. **Gamification and progression.** Missions, XP, levels, achievements and streaks.
6. **Context-aware assistance.** The assistant, missions and the case-strength meter point to
   the next useful step for this project.
7. **Clear feedback and satisfying interactions.** Every action answers immediately: toasts,
   meters, celebrations for real milestones.

## Guard rails (these win over visual effects)

- **Usability first.** Effects never slow a task down or hide a control. Forms and editors stay
  plain and readable; the HUD layer lives on the dashboard.
- **Accessibility.** WCAG AA contrast, full keyboard use, names for every control, 44px touch
  targets, a text alternative for every chart, and `prefers-reduced-motion` respected
  everywhere. Checked in CI at five screen widths.
- **Accuracy.** Every number, XP point, mission and achievement is derived from real data.
  Nothing is faked to look busy, and gamification never rewards volume over quality (ready,
  complete cases earn the most).
- **Professional credibility.** Plain language and real QA terms; celebrations are brief and
  never block work; anything playful can be turned off (HUD mode toggle).
- **Simple, not simplistic.** Complex workflows get a simple first step, and the detail stays
  one click away: charts have tables, findings name the data behind them, and defaults can be
  overridden.

## Two users to design for

- **A first-time QA learner** must understand every screen without training: words over
  jargon, guidance in missions and tips, and the Learning Lab one step away.
- **An experienced QA engineer** must find it powerful: keyboard shortcuts, command palette,
  bulk-friendly lists, and real techniques (BVA, pairwise, decision tables, risk).

## Checklist for UI pull requests

- [ ] Does it make the task faster or clearer for both a learner and an expert?
- [ ] Is every visual element backed by real data or a real action?
- [ ] Keyboard, screen reader, reduced motion and the five viewport checks pass?
- [ ] Does feedback appear within one interaction?
- [ ] Can the playful layer be turned off without losing function?
