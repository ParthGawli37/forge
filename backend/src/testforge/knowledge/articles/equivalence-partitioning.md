---
title: Equivalence partitioning
tags: test-design,black-box,technique
aliases: equivalence partitioning,equivalence classes,equivalence class partitioning,ep
---
Equivalence partitioning (EP) divides inputs into groups that the system should treat the same way. Testing one value per group gives good coverage with few tests.

## How to apply it
1. List each input and its rules.
2. Split the possible values into valid and invalid partitions. For a quantity of 1 to 10: below 1, 1 to 10, above 10, and non-numbers.
3. Pick one representative from each partition.

## Why it works
If the code handles 5 correctly, it very likely handles 6 correctly too, because both follow the same path. Testing both adds little.

## Pitfalls
- Partitions are a hypothesis about the code. If the rules differ inside a range (a discount from 5 items), split it.
- Test invalid partitions one at a time, otherwise one error can hide another.
- Pair EP with boundary value analysis, which tests the edges between partitions.
