---
title: Writing effective bug reports
tags: defects,documentation,basics
aliases: bug report,bug reports,defect report,writing bug reports
---
A bug report should let a developer reproduce the problem quickly and understand why it matters.

## What to include
- Title: the symptom and where ("Checkout total ignores coupon on mobile Safari").
- Steps to reproduce: numbered, minimal, starting from a known state.
- Expected result and actual result, side by side.
- Environment: build or version, browser, device, account type, test data.
- Evidence: screenshot, video, console or network logs, trace file.
- Severity and priority, with a one-line reason.

## Good habits
- Reproduce it twice before filing, and note if it is intermittent.
- One bug per report.
- Stay factual and neutral: describe behaviour, not people.
- Search for duplicates first.

## A quick check
Could someone who has never seen the feature reproduce it from your report alone? If not, add detail.
