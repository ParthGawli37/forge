---
title: Writing good test cases
tags: test-cases,documentation,basics
aliases: writing test cases,how to write test cases,good test cases,test case design
---
A good test case lets someone else run it and reach the same verdict without asking you questions.

## Parts of a test case
- Title: what is checked, in plain words ("Refund is rejected after 30 days").
- Preconditions: the state needed before step one (a delivered order older than 30 days).
- Steps: short actions, one per step.
- Expected result: what should be observed, specific and checkable.
- Priority and status: how important it is and whether it is ready to run.

## Habits that help
- Test one idea per case. Long cases hide which part failed.
- Write expected results as facts ("Error 'Refund window closed' is shown"), not feelings ("works fine").
- Avoid hard-coded data that will go stale; describe it instead.
- Link the case to the requirement or story it covers.

## In FORGE
Each test case has a title, preconditions, ordered steps with expected results, a priority and a status (draft, ready, deprecated).
