---
title: Test data management
tags: test-data,process
aliases: test data,test data management
---
Good test data makes tests reliable and realistic; bad data causes false failures and hidden bugs.

## Principles
- Independent: each test creates or owns its data, so tests can run in any order.
- Representative: include realistic edge cases such as long names, accents, time zones and leap days.
- Safe: never copy real personal data into test environments without masking.
- Reproducible: the same setup gives the same data.

## Techniques
- Factories or builders that create valid objects with overrides.
- Seed scripts for shared reference data.
- Unique values per run (timestamps or random suffixes) to avoid collisions.
- Clean-up through transactions that roll back, or isolated databases.
