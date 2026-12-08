# ADR 0037: forge-agent drives Android apps through Appium, with its own small client

- Status: Accepted
- Date: 2026-12-08
- Builds on: ADR 0035 (forge-agent), ADR 0017 (device lab), ADR 0034 (ALIE)

## Context

Parth tests Android apps on his Windows PC with BlueStacks, and wants the same agent to drive
them that drives his browser (QA4). The agent already has a `Driver` protocol and a step model
that the browser implements. Appium with the UiAutomator2 driver is the standard way to automate
Android from a PC: it works with BlueStacks (ADB on `127.0.0.1:5555`), Android Studio's
emulator, Genymotion and USB phones, and testers already know it.

## Decision

1. **Appium + UiAutomator2, run by the tester.** The agent connects to an Appium server on the
   tester's computer (default `http://127.0.0.1:4723`); Appium reaches the device over ADB.
   The agent installs nothing on the device itself beyond what Appium does.
2. **Our own W3C client, no Selenium.** `forge_agent.appium` speaks the WebDriver wire format
   with the standard library (about fifteen commands: source, elements, rect, click, clear,
   value, screenshot, logcat, and `mobile:` commands for keys, swipes, launching and deep
   links). The Appium Python client would pull in Selenium for the same calls, and a plain
   client is easy to test against a fake server. The package keeps one runtime dependency.
3. **Find in the hierarchy, act on a checked handle.** The driver reads the whole UiAutomator2
   hierarchy and picks the one visible node a target names (text, accessibility label,
   resource id, hint, the label before a field), refusing two matches as the browser does.
   It then asks Appium for that exact node by its position and checks that the element's
   class, resource id, label, text and rectangle still match; if the screen changed, it reads
   it again. A key pressed "in" a field goes only once that field reports focus. A tap on a label taps its row; a
   check reads the state back.
4. **Same scenarios, a few new steps.** `launch app "com.x"`, `swipe up|down|left|right`,
   `scroll to "X"` and `press back|home` join the language. The browser runs `swipe` and
   `scroll to` too; `expect url` and `expect title` are refused before an Android run starts.
5. **Safety.** `noReset` is always on, so a run never wipes the tester's app data. `open` sends
   only http(s) deep links. No ADB shell: `devices` runs only `adb devices` and `adb connect`
   with a validated host:port. Android cannot black out part of a screenshot reliably, so a
   screenshot is withheld whenever a secret is readable on screen, in one element or spread
   over several, checked before and after the capture (password fields show dots and are fine).
   Error and logcat text is shortened only after secrets are removed. Only crash and ANR lines from logcat are kept as evidence.
6. **Helpers for testers.** `forge-agent devices` lists ADB devices (finding BlueStacks' own
   `HD-Adb.exe` when adb is not installed) and checks Appium; `forge-agent inspect` lists the
   elements on the current screen with the scenario line that names each one.

## Consequences

- Android runs produce the same `report.json`, so QA2's import, drafts and screenshots work
  for apps unchanged (a failed `launch` is drafted as a Navigation failure).
- The tester installs Node.js, Appium and the UiAutomator2 driver once. That is a step on
  Parth's PC and needs his approval.
- Tests use a fake app behind the driver protocol and a fake Appium server over HTTP; no
  emulator runs in CI (no KVM there). The first run on a real device is the live check.
- Not yet: Android `explore` (drafting cases from a screen), WebViews, multi-touch gestures,
  iOS. ALIE's Appium adapter (AL13) can reuse this client.
