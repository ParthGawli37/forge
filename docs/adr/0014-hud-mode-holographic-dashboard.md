# ADR 0014: HUD mode, a holographic layer on mission control

- Status: Accepted
- Date: 2026-12-05

## Context

After seeing the control-center redesign (ADR 0013), Parth asked for an interactive, 3D,
holographic interface in the spirit of film HUDs. Copying a film's look or assets is not an
option. The style must be our own, practical work screens must stay readable, and ADR 0011 and
0013 constraints (CSP, every screen size, reduced motion, small bundle) still hold.

## Decision

1. **HUD mode is a layer, not a second app.** A `hud` class on the mission control section adds
   holographic styling: translucent gradient panels, scan-line texture, corner brackets, glowing
   numbers, a boot-up reveal and a sweeping scan beam. Forms, the editor and lists elsewhere are
   unchanged.
2. **On by default, remembered per browser.** A toggle in the dashboard header and a palette
   command switch it (`localStorage` key `forge:hud`, via `useSyncExternalStore`).
3. **Depth through CSS 3D, not WebGL.** The board tilts up to 3° towards a mouse pointer
   (`perspective` + `rotateX/Y` from CSS variables set through CSSOM, allowed by the CSP);
   hovered panels lift with `translateZ`.
4. **Generated QA charts, not fixed visuals.** Parth rejected a decorative globe: charts must be
   industry-meaningful and generated from the data. `insights.ts` runs five generators over the
   workspace's cases: risk matrix (priority × status), suite coverage (project × suite),
   readiness by project, test design quality (complete / missing expected / no steps) and
   priority mix. Each writes a one-sentence finding and a severity score; the most urgent chart
   is shown first and the finding is typed out like a console readout. One generic rotatable 3D
   bar renderer draws any of them, with a hidden table per chart. Run trends and defects by
   severity join as generators when runs (M17) and defects (M16) exist.
5. **Radial quick actions.** A floating launcher fans five actions in a quarter circle; a readout
   names the focused action. It is a real menu (`aria-haspopup`, `role=menu`, focus moves in,
   Escape closes and returns focus); every item has a name; a scrim closes it on tap.
6. **Lite mode.** No tilt and no scan beam when the user prefers reduced motion, on coarse
   pointers, or on devices reporting ≤ 4 cores or ≤ 4 GB memory. The look stays; the movement
   goes.

## Consequences

- Still no new dependencies; the chart renderer stays one small lazy chunk.
- The radial menu sits bottom-right, so toasts moved to the top-right.
- Tilt could make small text harder to read; it is capped at 3° and resets when the pointer
  leaves.
