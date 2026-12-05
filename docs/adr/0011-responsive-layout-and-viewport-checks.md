# ADR 0011: Responsive layout for every screen size, checked in CI

- Status: Accepted
- Date: 2026-12-05

## Context

Parth asked (5 Dec 2026) that FORGE work on every device screen: phones, tablets, laptops and
large displays. A PWA that is installed on a phone must be usable there, not just shrink.

## Decision

1. **One stylesheet, four ranges** (`src/index.css`): phone < 640px, tablet 640-1023px,
   laptop >= 1024px, large >= 1600px. No CSS framework.
2. **Phone patterns:** a top bar with a Menu button (`aria-expanded`, closes on navigation)
   replaces the sidebar; tables become one labelled card per row (`data-label`); the
   conversation list becomes a horizontal strip; full-width primary actions.
3. **Touch:** every control is at least 44px tall; `:focus-visible` outlines for keyboards.
4. **CI checks at five viewports** (320, 390, 820, 1366, 1920 px wide) in Playwright projects.
   For every signed-in page and the login page: nothing is wider than the screen, navigation is
   reachable (Menu on phones, sidebar elsewhere), and touch targets are 44px on touch devices.
   Screenshots are attached to the report. One seeded account is shared through a setup project.
5. **Future pages** join the `PAGES` list in `e2e/responsive.spec.ts`; the PR checklist says so.

## Consequences

- A layout regression on any size fails CI.
- The checks cover geometry, not taste: visual review of the attached screenshots still matters.
