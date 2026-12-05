---
title: Boundary value analysis
tags: test-design,black-box,technique
aliases: boundary value analysis,bva,boundary values,boundary testing
---
Boundary value analysis (BVA) targets the edges of input ranges, because off-by-one mistakes cluster there. If a field accepts ages 18 to 65, the interesting values are 17, 18, 65 and 66, not 40.

## How to apply it
1. Find each input with an ordered range (numbers, dates, lengths, counts).
2. Identify the minimum and maximum valid values.
3. Test the boundary itself and the nearest invalid neighbour on each side. Two-value BVA uses min, min-1, max, max+1; three-value BVA also adds min+1 and max-1.

## Example
A password must be 12 to 128 characters. Test 11 (rejected), 12 (accepted), 128 (accepted) and 129 (rejected).

## Tips
- Combine BVA with equivalence partitioning: partitions tell you where the boundaries are.
- Remember hidden boundaries: database column sizes, integer overflow, time zones, and the end of a month.
- Ask FORGE to generate boundary values for a range, for example "boundary values between 1 and 100".
