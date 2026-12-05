---
title: Pairwise testing
tags: test-design,combinatorial,technique
aliases: pairwise testing,pairwise,all-pairs testing,combinatorial testing
---
Pairwise (all-pairs) testing picks a small set of test configurations so that every pair of parameter values appears together at least once.

## Why pairs
Most configuration bugs are caused by a single value or by the interaction of two. Testing every combination explodes quickly: 4 browsers x 3 operating systems x 3 languages x 2 themes is 72 runs. All pairs can usually be covered in about 12.

## How to do it
1. List the parameters and their values.
2. Remove impossible combinations (Safari on Windows) as constraints.
3. Generate a covering array with a tool or algorithm such as IPOG.
4. Add a few high-risk full combinations by hand.

## Limits
Pairwise misses bugs that need three or more values together. Use it to cut a huge space down, not as proof of correctness.
