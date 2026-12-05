---
title: Flaky tests
tags: automation,reliability
aliases: flaky tests,flaky test,flakiness,flaky,fail randomly,intermittent failures,random failures
---
A flaky test sometimes passes and sometimes fails without any code change. Flaky tests erode trust until people ignore real failures.

## Common causes
- Timing: waiting a fixed time instead of for a condition.
- Shared state: tests depending on data or order from other tests.
- Unstable data: dates, random values, records created at the same instant without a stable sort.
- Environment: slow services, network, rate limits.

## How to handle them
1. Reproduce: run the test many times, in isolation and in the suite.
2. Find the root cause; "flaky" is a symptom, not a cause.
3. Fix it. Quarantining should be short and tracked, never a way to hide failures.

## Prevention
Independent test data, condition-based waits, deterministic ordering, and treating every intermittent failure as a bug.
