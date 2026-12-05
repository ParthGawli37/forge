---
title: Regression testing
tags: test-types,automation
aliases: regression testing,regression,regression suite
---
Regression testing checks that changes have not broken behaviour that used to work.

## Choosing what to run
Running everything every time is ideal but often too slow. Prioritise:
- Areas touched by the change and their neighbours.
- Core business flows (sign-up, purchase, payment).
- Places with a history of defects.

## Automation
Regression suites are the best candidates for automation because they repeat often. Keep them fast and reliable; a flaky suite gets ignored.

## Keep the suite healthy
- Remove or update tests for behaviour that changed on purpose.
- Add a regression test for every escaped bug, so it cannot return silently.
- Track run time and flakiness as metrics.
