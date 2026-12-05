# ADR 0013: Control-center UI, progress mechanics and quick bug capture

- Status: Accepted
- Date: 2026-12-05

## Context

Parth (5 Dec 2026) found the plain UI boring. He asked for a control-center dashboard with smart,
slick animation, 3D graphs, a quick screenshot, QA work that feels fun rather than "boring
clicks", and a user who feels like a hero. The constraints from earlier ADRs still hold: strict
CSP with no inline styles or third-party origins (ADR 0008), every screen size checked in CI
(ADR 0011), small bundle, accessibility.

## Decision

1. **Dark control-center theme in plain CSS.** Glass panels over a slowly drifting grid,
   cyan/violet accents, status colours (ready lime, draft amber, deprecated slate). No CSS
   framework, no web fonts (CSP and cost). Breakpoints and class names from ADR 0011 are kept so
   pages added by other milestones pick up the theme without changes.
2. **Mission control is the workspace home** (`/w/:id`). Projects stay on that page as a section
   and also get `/w/:id/projects`. The dashboard shows counting-up stat tiles, a readiness ring,
   missions and a hero card (level, rank, streak).
3. **3D chart without a 3D library.** `Bars3D` draws projects × status bars on a 2D canvas with a
   ~60-line projection (`projection.ts`, unit tested), painter's-algorithm sorting and polygon
   hit testing. It is lazy-loaded as its own chunk (about 3 KB gzipped). Three.js and chart
   libraries were rejected: 150 KB+ gzipped for one chart. The data is also in a visually hidden
   table for screen readers; the canvas rotates with drag or arrow keys.
4. **Progress mechanics are derived, not stored.** XP, level, rank and missions are pure
   functions of the workspace's test cases (`stats.ts`), so they are deterministic, testable and
   need no schema. XP rewards finished work (ready cases 30, drafts 10, steps 2, complete cases
   5). Only the visit streak is kept, in `localStorage`, keyed by user id; nothing personal.
5. **Feedback where the work happens.** A live case-strength meter in the editor with the next
   fix; a toast with XP for saves; a confetti burst when a case becomes ready or a bug report is
   copied.
6. **Command palette** (Ctrl/⌘+K) on a native `<dialog>`: jump to pages and projects, start a
   test case in a project, start a capture. Fuzzy subsequence matching, keyboard first.
7. **Quick bug capture** (Capture button, Alt+Shift+S). "Quick screen shot" was read as fast
   capture for bug reports. `getDisplayMedia` grabs one frame of the tab and stops sharing at
   once; the user annotates (box, pen, undo), writes notes, then copies the image, downloads a
   PNG or copies a Markdown bug report with the environment filled in. Phones (no
   `getDisplayMedia`) paste or pick an image. Images are data URLs (the CSP allows `data:`
   images, not `blob:`), never uploaded. When defects land (M16) the report becomes a draft
   defect with the image as an attachment.
8. **Motion is optional.** Every animation is decorative; `prefers-reduced-motion` stops CSS
   animation, the chart's auto-rotation, count-ups and confetti. Entry animations translate but
   never scale, so measured sizes stay true.

## Consequences

- No new runtime dependencies. Main bundle grows by the theme and shell; the chart is lazy.
- The dashboard asks for each project's first page of cases (one request per project). Fine for
  an MVP workspace; a server-side stats endpoint replaces it later (TECHNICAL_DEBT).
- Dark only for now; contrast was checked for text on panels (muted text 7:1).
- Gamification can feel childish if overdone: it stays in the dashboard, toasts and one meter,
  never blocks work, and every number is real.
