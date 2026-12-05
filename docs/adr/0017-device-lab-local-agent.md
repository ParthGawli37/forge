# ADR 0017: Device lab as the first toolset of the local agent

- Status: Proposed (design accepted for planning; implementation after the MVP core QA milestones)
- Date: 2026-12-05

## Context

Parth (5 Dec 2026) asked for an in-app browser and Android/iPhone devices inside FORGE, so manual
testing of websites and mobile apps on a PC needs no Android Studio, and for FORGE to fetch the
tools it needs and pick up elements while he explores. Websites refuse to be framed, so a real
browser must run somewhere. Android devices are reachable only from the machine they are attached
to. The PRD (FR-09) and SAD (section 3) already call for a separately installed local agent that
authenticates with the backend, registers tools and executes approved operations, and the PRD keeps
complete mobile automation orchestration out of the MVP. Full design:
[docs/design/device-lab.md](../design/device-lab.md).

## Decision

1. **One local agent, `forge-agent`, in a new top-level `agent/` package**, Python 3.13, installed on
   the tester's PC with `uv tool install`. The device lab is its first toolset (browser, Android).
   Product-independent agent plumbing (protocol, pairing, tickets, registry) lives in
   `forge_core.agents`; QA meaning lives in `testforge.devicelab`. `agent/` and the backend packages
   import nothing from each other; they share a versioned JSON Schema protocol with generated types
   and a CI drift check.
2. **Two planes.** Control (pairing, tool registration, session start and end, privileged operations
   with approval and audit) goes through the backend as the SAD describes. The stream (video and
   input) goes directly between the FORGE tab and the agent on `ws://127.0.0.1:47821`, authorised by
   a 60-second, single-use ticket the backend signs with Ed25519.
3. **The browser runs on the tester's PC** (Playwright Chromium, throwaway profile, CDP screencast and
   input), not on the server: free, reaches sites under test on localhost, and no server-side SSRF.
4. **Android through ADB and a pinned scrcpy server**, decoded in the page with WebCodecs, for both
   emulator and USB phone. Screenshot polling ships first as a simpler slice.
5. **Emulator without Android Studio** via `sdkmanager`/`avdmanager`, headless, WHPX only (AEHD ends on
   31 Dec 2026, HAXM is no longer used). Setup downloads pinned, checksummed versions into the user's
   profile after an approval; the tester accepts the SDK license themselves.
6. **Exploration capture is native and deterministic**: accessibility tree (CDP) and UI Automator
   dumps, derived locators, a screen map and small explainable findings rules, producing drafts that
   need approval.
7. **iOS is deferred** to a Mac agent or a paid cloud adapter, decided with Parth (paid needs approval).

## Consequences

- FR-09 gets a concrete first use and an end-to-end security design before any code.
- The SPA CSP gains one `connect-src` entry (`ws://127.0.0.1:47821`); everything else stays strict.
- A third deployable (the agent) needs its own CI job, release notes and version checks with the backend.
- Device features can be "Verified" only after running on a real PC with a phone or emulator.
- The agent is the highest-risk component: it gets a dedicated security review in DL1 and is part
  of the M20 security pass.

## Alternatives considered

- **Iframe browser:** blocked by `X-Frame-Options`/`frame-ancestors` on most sites and by our CSP.
- **Server-side browser streamed from the backend:** costs money when hosted, adds latency, and lets
  users make the server fetch arbitrary URLs (SSRF). Possible later as an opt-in paid feature.
- **Everything through the backend (SAD as written):** simplest trust model, but video and input
  would cross the internet twice; kept for control, not for the stream.
- **Emulator gRPC/WebRTC stream:** emulator only; scrcpy covers phones and emulators with one path.
- **Electron desktop app instead of a PWA plus agent:** larger, duplicates the web app, and the PRD
  is web-first.
- **Bundling the Android SDK:** its license forbids redistribution; it is downloaded from Google on
  the tester's PC.
