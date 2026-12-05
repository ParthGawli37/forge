# Device lab: in-app browser and Android devices inside FORGE

- Status: Proposed design (ADR 0017). Implementation starts after the MVP's core QA milestones.
- Date: 2026-12-05
- Asked for by: Parth, 5 Dec 2026

## 1. The goal in one paragraph

A tester should be able to open FORGE on a Windows PC and, without opening Android Studio,
(a) browse any website in a real browser shown inside FORGE, (b) see that site in phone-sized
frames, and (c) run and tap through an Android app on an emulator or on a real phone plugged in
over USB, shown inside FORGE in a phone frame. While they explore, FORGE records the screens and
elements it sees and turns findings into draft test cases and draft defects. FORGE also sets up
the tools it needs (emulator, phone images, mirroring) for the tester, after asking.

Parth confirmed (5 Dec 2026) that "going around look for tools, it should fetch them in" means
both of the following: automatic setup of the needed tools, and capturing elements while
exploring.

## 2. What is and is not possible

| Want | Possible? | How | Cost |
| --- | --- | --- | --- |
| Real browser inside FORGE with click and type | Yes | A real Chromium runs on the tester's PC and streams its screen into FORGE. An `<iframe>` will not work: most sites forbid framing (`X-Frame-Options`, `frame-ancestors`), and FORGE's own CSP forbids it too. | Free |
| Website in an Android or iPhone frame | Yes, as an approximation | Chromium device emulation (viewport, pixel ratio, user agent, touch). It is still Chromium, not Safari. | Free |
| Android app on an emulator, without Android Studio | Yes | Google's command-line SDK tools install the emulator and a system image; the emulator runs headless (`-no-window`) and FORGE shows its screen. | Free; needs virtualization on the PC |
| Real Android phone over USB | Yes | ADB plus the scrcpy server (Apache 2.0) mirror and control the phone. | Free |
| iPhone app on Windows | No free way | Apple's simulator runs only on a Mac. Options: a Mac later, or a paid device cloud. | Mac, or paid (needs approval) |
| Elements captured while exploring | Yes | Browser: the accessibility tree over the Chrome DevTools Protocol. Android: the UI Automator hierarchy dump. | Free |
| Tools fetched automatically | Yes, with consent | The local agent downloads pinned, checksummed versions from Google and GitHub after the tester agrees, and the tester accepts Google's SDK license themselves. | Free (several GB of disk) |

## 3. Facts checked (December 2026)

- **Emulator acceleration on Windows.** WHPX (Windows Hypervisor Platform, Windows 10 1803+) is the
  recommended hypervisor. The AEHD driver is scheduled for sunset on 31 December 2026 and HAXM is
  no longer used, so FORGE supports WHPX only. Virtualization (VT-x or AMD-V) must be on in the
  BIOS. Source: [Configure hardware acceleration](https://developer.android.com/studio/run/emulator-acceleration).
- **Headless emulator.** `emulator @avd -no-window -no-audio -no-snapshot-save -gpu ...` runs with
  no window; `-port` sets the console port (ADB uses port + 1). AVDs are created with `sdkmanager`
  and `avdmanager` from the command-line tools. Source:
  [Start the emulator from the command line](https://developer.android.com/studio/run/emulator-commandline).
- **Android CLI.** Google released an `android` command (`android sdk install`, `android emulator`)
  in preview in April 2026. FORGE starts with the stable `sdkmanager`/`avdmanager` and reviews the
  Android CLI once it leaves preview. Source:
  [Android Developers Blog, April 2026](https://android-developers.googleblog.com/2026/04/build-android-apps-3x-faster-using-any-agent.html).
- **scrcpy.** Actively maintained: 4.0 (May 2026) added resizable virtual displays, 4.1 VP8/VP9,
  5.0 (October 2026) hardware decoding on the desktop. FORGE uses only its device-side server and
  pins one version, because the protocol between server and client can change between releases.
  Sources: [scrcpy 4.0](https://ubuntuhandbook.org/index.php/2026/05/scrcpy-4-0-resizable-virtual-display/),
  [scrcpy 5.0](https://androidauthority.com/scrcpy-5-0-update-hardware-decoding-3719521).
- **Decoding in the browser.** `@yume-chan/scrcpy-decoder-webcodecs` (MIT, part of Tango/ya-webadb)
  decodes the H.264 stream with the WebCodecs API. Source:
  [package README](https://unpkg.com/@yume-chan/scrcpy-decoder-webcodecs@2.1.0/README.md).
- **Browser streaming.** CDP `Page.startScreencast` sends JPEG frames that must be acknowledged
  (built-in back-pressure); `Input.dispatchMouseEvent`, `Input.dispatchKeyEvent`,
  `Input.insertText` send input. Playwright exposes CDP sessions for Chromium.
- **Calling the PC from a hosted FORGE page.** Chrome's Local Network Access asks the user once
  before a public HTTPS page may reach `127.0.0.1`. `ws://127.0.0.1` and `ws://localhost` are exempt
  from mixed-content blocking. Pages served from `http://localhost` (FORGE in development) are not
  prompted. Source: [Local Network Access](https://developer.chrome.com/docs/modern-web-guidance/guides/security/local-network-access).
- **iOS clouds.** Appetize's free plan is 30 minutes a month with 3-minute sessions; the cheapest
  paid plan is $59 a month. Source: [Appetize pricing](https://appetize.io/pricing).

## 4. Architecture

### 4.1 The big decision: this is the PRD's local agent

The PRD's FR-09 "Local Agent" and the SAD's section 3 already describe a separately installed
program that authenticates with the backend, registers tools, receives authorised tasks and
records logs, so that "the web application must not receive unrestricted access to a user's
computer". The device lab is that local agent's first toolset. We build one agent, not a
special-purpose helper.

One change from the SAD's picture, recorded in ADR 0017: the SAD routes everything through the
backend. Live video at 30 to 60 frames a second and every tap would then cross the internet twice
when FORGE is hosted, adding latency and bandwidth cost. So the agent has two planes:

- **Control plane, through the backend (as the SAD says).** Pairing, tool registration, the start
  and end of every device session, privileged operations (download tools, create an emulator,
  install an APK) with approval and an audit record.
- **Stream plane, direct on the PC.** Video frames and taps go between the FORGE tab and the agent
  over `ws://127.0.0.1`, authorised by a short-lived ticket the backend signed.

```mermaid
flowchart LR
  subgraph PC["Tester's Windows PC"]
    TAB["FORGE tab<br/>Device lab page"]
    subgraph AGENT["forge-agent (local, 127.0.0.1 only)"]
      AC["Agent core<br/>pairing, tickets, tool registry, audit"]
      BT["Browser toolset<br/>Playwright Chromium, CDP"]
      AT["Android toolset<br/>ADB, scrcpy server, emulator"]
    end
    CH["Chromium<br/>throwaway profile"]
    EMU["Android emulator<br/>headless, WHPX"]
    PHONE["USB phone"]
  end
  BE["FORGE backend<br/>local agent API, approvals, audit"]
  TAB -- "HTTPS: session cookie" --> BE
  AC -- "outbound WebSocket: agent credential" --> BE
  TAB -- "ws://127.0.0.1: stream ticket" --> AC
  BT --> CH
  AT --> EMU
  AT --> PHONE
```

When FORGE runs entirely on the PC (today's development setup), the same design works with the
backend on `localhost`.

### 4.2 Components

| Component | Where | Responsibility |
| --- | --- | --- |
| `forge-agent` core | New top-level `agent/` package (Python 3.13, own `pyproject.toml`, installed with `uv tool install`) | Loopback server, pairing, ticket checks, outbound backend connection, tool registry, local audit log, setup manager |
| Browser toolset | `agent/src/forge_agent/browser/` | Launch Chromium with a throwaway profile, screencast, input, device presets, accessibility snapshot |
| Android toolset | `agent/src/forge_agent/android/` | ADB device list, scrcpy server stream and control, emulator lifecycle, APK install, UI hierarchy, crash watch in logcat |
| Local agent API | `forge_core.agents` (protocol, pairing, tickets, registry: product-independent) plus `forge_app` routers | Pair agents, list them, issue stream tickets, record sessions and audit events, route approvals through the M13 runtime |
| Device lab pack | `testforge.devicelab` | QA meaning: exploration sessions, findings rules, turning captures into draft test cases and draft defects |
| Device lab page | `frontend/src/features/devicelab/` | Agent status, device picker, phone frame, canvas viewer, toolbar (home, back, rotate, screenshot, install APK), exploration panel |

Boundaries: `agent/` imports nothing from the backend packages and they import nothing from it.
They share only a versioned protocol (JSON Schema in `agent/protocol/`), from which Python models
and TypeScript types are generated, with a CI drift check like the API types (ADR 0007).
`forge_core.agents` knows nothing about Android or QA, so ULTRON can reuse the agent with other
toolsets.

### 4.3 Flows

**Pairing (once per PC).**
1. Device lab page, "Connect this PC". The backend creates a pairing code (8 characters, 10
   minutes, single use) for this user and workspace.
2. The tester runs `forge-agent pair <code>` (or pastes it into the agent's prompt).
3. The agent sends the code with a fresh key pair's public key; the backend returns an agent id
   and records the public key. The private key stays in Windows Credential Manager (`keyring`).
4. The agent keeps one outbound WebSocket to the backend, proving itself by signing a challenge.
5. FORGE shows "PC connected" with the agent's name, version and tools; the tester can revoke it.

**Starting a device session.**
1. The page asks the backend for a stream ticket for agent A, tool `android.view`, device D.
2. The backend checks the user may use agent A in this workspace and returns a ticket signed with
   the backend's Ed25519 key (the agent received the public key at pairing). The ticket lasts 60
   seconds, is single use and is bound to user, workspace, agent, tool, device and the page's
   origin.
3. The page opens `ws://127.0.0.1:47821/v1/stream?ticket=...`. The agent checks Host, Origin,
   signature, expiry and nonce, then streams. The session id goes to the backend audit log.

**Setup on first use ("fetch the tools in").**
1. Preflight, read-only: Windows version, CPU virtualization, WHPX enabled, free RAM and disk, an
   existing SDK, ADB on PATH. FORGE shows the results in plain words and what to fix.
2. The setup plan lists every download with size and source. The tester approves in FORGE (an
   approval request through the M13 runtime, recorded in the audit log).
3. The tester reads and accepts the Android SDK license in the agent's terminal themselves. FORGE
   never accepts it for them.
4. The agent downloads pinned versions over HTTPS from `dl.google.com` and the scrcpy GitHub
   releases, checks SHA-256 against values in the agent's source, installs into
   `%LOCALAPPDATA%\FORGE\sdk` (never system folders, no admin rights), and creates one default AVD.
5. Things the agent cannot do for the tester: enabling virtualization in the BIOS, and turning on
   Windows Hypervisor Platform (an admin feature plus restart). FORGE shows exact steps.

**Exploring and capturing ("pick up elements as I explore").**
- Every action (navigate, tap, type, back) becomes an event with a timestamp, a screenshot
  thumbnail and the screen identity (URL and title; Android package and activity).
- After the screen settles, the agent snapshots its elements: the CDP accessibility tree
  (role, name, value, bounds) for websites, or `uiautomator dump` (resource id, text,
  content description, class, bounds, clickable) for Android.
- FORGE's native engine derives, deterministically: candidate locators (role plus name, label,
  test id; resource id, content description), a screen map (screens and the actions that link
  them), and findings from small, explainable rules: tap targets under 48 dp, images and buttons
  with no accessible name, a crash or ANR in logcat for the app's package, HTTP 4xx/5xx and console
  errors in the browser.
- The tester can turn a stretch of events into a draft test case (steps from actions, expected
  results to fill) or a finding into a draft defect with the screenshot, device, OS version and
  log excerpt. Drafts need the tester's approval, as in the Playwright import design.

### 4.4 Experience (Parth's UX principle, 5 Dec 2026)

TESTFORGE must be easy, engaging and credible, never a conventional enterprise dashboard, and
never trading usability, accessibility or accuracy for effects. For the device lab that means:

**Feels simple, hides nothing.**
- One "Test on a device" button anywhere in TESTFORGE (and in the Ctrl/⌘+K palette). It opens a
  launcher with three big choices: Website, Android emulator, My phone. The agent, ADB, tickets
  and ports never appear unless something needs fixing.
- Setup is a guided checklist in plain words ("Virtualization is off. Here is how to turn it
  on"), each step with a live tick, the download size and a "why" link. An expert can expand the
  exact commands, versions and checksums the agent will use.
- The viewer is the hero: a large device in its frame, a slim toolbar (home, back, rotate,
  screenshot, install app, device picker) and a side panel that can be collapsed. Keyboard
  shortcuts for everything; a "pro" panel shows the element inspector, locators, logcat and
  network errors for experienced engineers.

**Engaging, with every number real.** Progress mechanics stay derived from real work, as in
ADR 0013:
- Missions: "Explore 5 screens of the app", "Log a bug with evidence", "Check one screen for
  accessibility", "Test the same page on two phone sizes".
- XP for outcomes, not clicks: a new screen mapped, a finding confirmed, a draft accepted as a
  test case or defect. Rejected drafts give nothing, so gaming the score does not pay.
- Achievements such as "First device connected", "Crash catcher" (a crash from logcat turned
  into a defect), "Cross-device" (the same flow checked on three sizes). Streaks keep the ADR
  0013 rules.
- A live screen map grows as you explore, which is the interactive visualisation. Coverage
  reads "7 of the 12 screens seen", never a made-up percentage.

**Context-aware assistance from the native engine.** The assistant knows the current device,
app and screen. It suggests the next check from deterministic rules ("This form has no visible
label on 2 fields. Try empty, long and special-character input"), links the matching Knowledge
article for learners, and explains each finding with the rule that produced it.

**Clear, satisfying feedback.** Instant tap ripple on the canvas; a shutter flash and toast when
a screenshot is captured; a toast with XP when a draft is accepted; a calm, specific error state
when the device drops ("Phone disconnected. Plug it back in and FORGE will reconnect").

**Accessibility and credibility.** Every control is reachable by keyboard and labelled; the
device canvas has a text alternative (current screen name and its elements from the snapshot);
colour is never the only signal; `prefers-reduced-motion` turns off flashes and ripples;
contrast follows the control-center theme. Findings show their evidence and rule, so a QA lead
can trust them.

**First-time learner and experienced engineer.** Learner mode (the default for a new account)
shows short hints, the mission panel and Knowledge links. Pro mode puts the inspector, locators
and logs first and hides hints. Both use the same data; switching never loses work.

## 5. Security model

The agent can control devices on the tester's PC, so it is the riskiest component FORGE has.
Threats and controls:

| Threat | Control |
| --- | --- |
| Any website the tester visits calls the agent | Loopback only (`127.0.0.1`, never `0.0.0.0`); `Origin` must equal the paired FORGE origin; every stream needs a backend-signed ticket; Chrome's Local Network Access prompt is a further gate for hosted FORGE |
| DNS rebinding (an attacker's domain resolving to 127.0.0.1) | `Host` must be `127.0.0.1:<port>` or `localhost:<port>`; the ticket is bound to the origin |
| Stolen or replayed ticket | 60-second lifetime, single use (nonce cache), bound to user, agent, tool and device; never logged |
| Command injection | No shell, ever: subprocess calls take fixed argument lists (`shell=False`); input travels over the scrcpy control socket, not `adb shell input`; package names, AVD names and serials are checked against strict patterns; there is no "run command" tool |
| Agent used to read files | Tools are a closed list; APK install takes a file the tester picked in the browser, streamed to a temp file with a size cap and a ZIP signature check, deleted afterwards |
| Tampered downloads | Fixed hosts, HTTPS, pinned versions, SHA-256 checked before use |
| XSS in FORGE leading to device control | The strict CSP stays (ADR 0008); only `connect-src` gains `ws://127.0.0.1:47821`; tickets are short and narrow; privileged tools need approval through the backend, not just a ticket |
| Lost or shared PC | Revoke the agent in FORGE (the backend drops its key); the agent's private key lives in Credential Manager; `forge-agent unpair` wipes local state |
| In-app browser leaking the tester's own logins | Chromium runs with a fresh temporary profile per session, not the tester's Chrome profile; downloads off by default; `file://` and `chrome://` blocked |
| Privacy of screenshots and logs | Stay on the PC unless the tester attaches them to a defect; logcat excerpts are filtered to the app's package; the agent never logs tokens, keys or typed text |

Least privilege: the agent runs as the normal user, needs no admin rights, and exposes only the
tools the tester enabled. Every privileged action is listed in the agent's local log and the
backend audit log (FR-09 "audit logs").

## 6. Streaming design

- **Browser.** CDP screencast, JPEG at about 70% quality, at most 30 frames a second, each frame
  acknowledged before the next (back-pressure). The page draws frames on a canvas and maps pointer
  and keyboard events back to page coordinates. Device presets (Pixel, Galaxy, iPhone sizes) set
  viewport, pixel ratio, user agent and touch.
- **Android, first version.** `adb exec-out screencap -p` every few hundred milliseconds plus
  taps: simple, slow (2 to 5 frames a second), and a good first slice to learn ADB.
- **Android, smooth version.** Push the pinned scrcpy server to the device, read its raw H.264
  stream through an ADB forward, relay the bytes over the WebSocket, decode with WebCodecs in the
  page. Touch, keys and text go through the scrcpy control channel. Expect 30 to 60 frames a second
  with low latency on a USB phone or a local emulator.
- **One path for emulator and phone.** Both are ADB devices, so the same scrcpy path serves both.
  The emulator's own gRPC stream was considered and rejected: it works only for emulators.
- **Frames.** The phone frames are FORGE's own generic outlines drawn in CSS and SVG. No Apple or
  Google device artwork (trademarks).

## 7. iOS options (later)

1. **Website on iPhone sizes:** Chromium emulation now; Playwright's WebKit build later for a
   closer Safari rendering (WebKit has no CDP screencast, so it would stream screenshots).
2. **Simulator on a Mac:** a macOS build of the same agent with an iOS toolset using
   `xcrun simctl` (boot, install, screenshots, video) and a touch-injection helper. Needs a Mac.
3. **Paid device clouds** (Appetize, BrowserStack, others): an adapter behind the same viewer.
   Appetize free is 30 minutes a month in 3-minute sessions; paid starts at $59 a month. Needs
   Parth's approval before any account or spending.
4. **Real iPhone from Windows:** no practical free way to see and control it. Not planned.

## 8. Phasing

Starts after the MVP core QA milestones (the M13 runtime and M16 defects are prerequisites).
Each step is one PR, tested, and leaves `main` green.

| # | Milestone | Done when |
| --- | --- | --- |
| DL0 | This design, ADR 0017, roadmap entry | Merged |
| DL1 | Agent skeleton and local agent API: pairing, outbound connection, tickets, Host/Origin checks, preflight report, Device lab page showing agent status | Security tests pass (wrong origin, wrong host, expired, replayed, cross-workspace) |
| DL2 | In-app browser: Chromium screencast, input, URL bar, device presets and frames, screenshot into quick capture, "Test on a device" launcher and first missions | Playwright drives the Device lab page against a real agent in CI |
| DL3 | Real Android phone: device list, screencap viewer, taps and keys, install APK, screenshot to draft defect | Fake-ADB tests in CI; checked by hand on a phone |
| DL4 | Emulator setup and lifecycle: preflight, consented downloads with checksums, license step, AVD creation, headless start and stop | Checked on Parth's PC (needs his go-ahead to install) |
| DL5 | Smooth video and control with the scrcpy server and WebCodecs | 30+ frames a second measured on a phone and the emulator |
| DL6 | Exploration recorder: event log, element snapshots, locators, findings rules, draft test cases and defects, live screen map, learner and pro modes, achievements | Rule tests with recorded hierarchies; approval flow tested |
| DL7 | iOS: decide with Parth between a Mac agent and a paid cloud adapter | Decision recorded |

## 9. Risks

| Risk | Likelihood | Mitigation |
| --- | --- | --- |
| Parth's PC lacks RAM or virtualization for the emulator | Medium | Preflight first; a USB phone needs neither; document minimums (8 GB RAM, 10 GB disk) |
| WHPX conflicts or is off | Medium | Clear steps in FORGE; AEHD not supported because it ends in 2026 |
| scrcpy protocol changes | Medium | Pin one version with its checksum; contract tests against recorded streams; upgrade deliberately |
| Antivirus flags the agent | Low (Python via `uv tool`) | No packed `.exe` at first; code signing later needs a paid certificate (approval) |
| Agent becomes a remote-control backdoor | Low with controls, high impact | Section 5; a security review in DL1 and the M20 security pass |
| Scope creep into full mobile automation | Medium | PRD keeps full mobile automation orchestration out of the MVP; the device lab is for manual testing and capture |
| Licenses | Low | Android SDK downloaded from Google on the tester's PC, license accepted by the tester, never redistributed; scrcpy Apache 2.0 and the decoder MIT, both credited |

## 10. Testing strategy

- **Agent unit tests:** ticket verification, Host/Origin checks, name and serial patterns,
  argument lists (assert no shell), setup plan and checksum checks.
- **Fake ADB:** a stand-in `adb` that replays recorded outputs, so Android code is tested in CI
  without a device.
- **Protocol contract:** JSON Schema shared by agent, backend and frontend with a CI drift check.
- **Browser integration in CI:** CI already has Chromium; start the agent, open a fixture page,
  stream, click, assert the page changed.
- **Security tests:** a hostile origin, a rebinding Host, expired, replayed and cross-workspace
  tickets, injection strings in every text field.
- **Manual verification:** a real phone and the emulator on Parth's PC. A device-lab feature is
  "Verified" only after it ran there.
- **Emulator in CI (optional, later):** Linux runners can run an accelerated emulator, but it uses
  Actions minutes on a private repo; decide when DL4 lands.

## 11. What Parth will need to do (when the time comes)

Nothing now. Later, each with a go-ahead first: install the agent with `uv tool install`, approve
the downloads (a few GB), accept the Android SDK license, enable virtualization and Windows
Hypervisor Platform if preflight says so, and turn on USB debugging on a phone.

## 12. Learning notes

**Concepts.** ADB's three parts (client, server on port 5037, `adbd` on the device); emulator
(hardware virtualised, runs real Android) vs simulator (Apple's: runs iOS frameworks on macOS);
hypervisors and why WHPX needs virtualization in the BIOS; H.264 basics (NAL units, key frames,
why a new viewer must wait for a key frame); WebCodecs; the Chrome DevTools Protocol; screencast
back-pressure; WebSocket binary frames; loopback servers and why `0.0.0.0` is dangerous; DNS
rebinding and `Host` checks; CSRF and `Origin`; device pairing; signed, short-lived capability
tickets; least privilege; command injection and why `shell=False` matters; supply-chain checks
with pinned checksums; accessibility trees and locator strategy.

**Exercises.**
1. Install platform-tools only, plug in a phone with USB debugging on, and run `adb devices`,
   `adb shell getprop ro.build.version.release`, `adb exec-out screencap -p > s.png`.
2. Run `adb shell uiautomator dump /sdcard/ui.xml` and find the button you would tap; write the
   locator you would use.
3. Start Chromium with `--remote-debugging-port=9222`, open `http://127.0.0.1:9222/json`, and send
   `Page.captureScreenshot` over the WebSocket by hand.
4. Write a tiny loopback server that rejects a request whose `Host` is not `127.0.0.1`; attack it
   with `curl -H "Host: evil.example"`.

**Interview questions.**
- Why can't FORGE show any website in an iframe?
- What is the difference between an emulator and a simulator?
- How would you stream a device screen to a browser with low latency?
- What is DNS rebinding and how does a local service defend against it?
- Why is passing user text to `adb shell input text` risky, and what would you do instead?
- How do you design a local agent so a web app cannot take over the user's computer?
- How would you test Android-dependent code in CI without a device?
