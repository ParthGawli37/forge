---
title: The test pyramid
tags: strategy,automation
aliases: test pyramid,testing pyramid
---
The test pyramid suggests many fast low-level tests, fewer integration tests, and a small number of end-to-end tests.

## Layers
- Unit tests: one function or class, no network or database, milliseconds each.
- Integration or service tests: several parts together, such as an API with a real database.
- End-to-end tests: the whole system through the UI, like a user.

## Why this shape
Lower tests are faster, cheaper to maintain and pinpoint failures. End-to-end tests give confidence but are slow and fragile, so keep them to key journeys.

## Common anti-pattern
The ice-cream cone: mostly manual and UI tests, few unit tests. Feedback is slow and failures are hard to diagnose.

## Not a law
Some systems benefit from more integration tests (the "testing trophy"). Choose the mix that gives fast, trustworthy feedback for your product.
