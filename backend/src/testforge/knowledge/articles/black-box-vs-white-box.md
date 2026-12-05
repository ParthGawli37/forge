---
title: Black-box vs white-box testing
tags: fundamentals,test-design
aliases: black box testing,white box testing,black-box,white-box,glass box testing
---
Black-box testing designs tests from the outside, without looking at the code, using requirements and behaviour. White-box testing designs tests from the inside, using the code's structure.

## Black-box techniques
Equivalence partitioning, boundary value analysis, decision tables, state transitions, use cases, pairwise testing.

## White-box techniques
Statement coverage, branch coverage, condition coverage, path testing. Usually done by developers with unit tests and coverage tools.

## Grey-box
Testing from the outside with some knowledge of the inside, such as knowing the database schema while testing an API. Common for testers in practice.

## Note
Coverage numbers show what was executed, not that it was checked well. 100% coverage with weak assertions finds little.
