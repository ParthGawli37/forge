---
title: Functional vs non-functional testing
tags: test-types,basics
aliases: functional testing,non-functional testing,non functional testing
---
Functional testing checks what the system does. Non-functional testing checks how well it does it.

## Functional
Does the feature meet its requirements? Login with valid credentials succeeds; an invalid coupon is rejected; a report shows the right totals.

## Non-functional
Qualities of the system:
- Performance: response time, throughput, behaviour under load.
- Security: protection of data and access.
- Usability and accessibility: can people, including people using assistive technology, use it?
- Reliability: does it recover from failures?
- Compatibility: browsers, devices, screen sizes.

## Why the split matters
Non-functional problems often appear late and are expensive to fix. Plan for them from the start, with measurable targets such as "95% of searches answer in under 500 ms".
