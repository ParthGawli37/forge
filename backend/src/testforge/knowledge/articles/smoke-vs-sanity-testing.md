---
title: Smoke testing vs sanity testing
tags: test-types,basics
aliases: smoke testing,sanity testing,smoke test,sanity test
---
Both are quick checks, but they answer different questions.

## Smoke testing
"Is this build stable enough to test at all?" A broad, shallow pass over the most important paths: the app starts, login works, main pages load, a key transaction completes. Usually automated and run on every build.

## Sanity testing
"Does this specific change seem to work?" A narrow, focused check after a fix or small change, before deeper regression testing.

## How to remember
Smoke is wide and shallow; sanity is narrow and quick-deep.

## Example
After a new build: run the smoke suite (20 checks across the app). After a fix to the coupon calculation: sanity-check coupons with a few values before running the full checkout regression.
