---
title: Playwright basics for testers
tags: automation,playwright,ui
aliases: playwright,playwright tests
---
Playwright automates Chromium, Firefox and WebKit browsers for end-to-end tests.

## Core ideas
- Locators find elements the way users do: getByRole, getByLabel, getByText. Prefer them over CSS selectors.
- Auto-waiting: actions wait for elements to be ready, so explicit sleeps are rarely needed.
- Web-first assertions such as expect(locator).toBeVisible() retry until they pass or time out.
- Browser contexts are isolated, like separate incognito windows, which makes multi-user tests easy.

## Reports and traces
Playwright can write a JSON report and a trace with screenshots, network and console logs for each failure. FORGE can import the JSON report and turn failures into draft defects for review.

## Good habits
- One user journey per test; independent data per test.
- Avoid waiting for fixed times.
- Run in CI on every change.
