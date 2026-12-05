---
title: Defect life cycle
tags: defects,process,basics
aliases: defect life cycle,bug life cycle,defect lifecycle,bug lifecycle
---
The defect life cycle is the set of states a bug moves through from discovery to closure.

## Typical states
New, then Triaged (accepted, rejected, duplicate or deferred), then In progress, then Fixed, then Verified by a tester, then Closed. A bug that fails verification is Reopened.

## Why it matters
- Everyone knows who acts next.
- Metrics such as time to fix and reopen rate come from state changes.
- Verification by a tester (not the developer) is the step that proves the fix.

## Good practice
- Record the build where a fix was verified.
- Write a short note when rejecting or deferring, so the decision can be revisited.
- Keep the state machine simple; every extra state is a place for bugs to get stuck.
