---
title: Decision table testing
tags: test-design,black-box,technique,business-rules
aliases: decision table testing,decision table,decision tables
---
A decision table lists combinations of conditions and the action expected for each. It is the clearest way to test business rules with several inputs.

## Building a table
1. List the conditions (for example: member? order over 50? coupon valid?).
2. List the actions (free shipping, 10% discount).
3. Write one column (a rule) per combination. With n yes/no conditions there are 2^n rules.
4. Fill in the expected actions for every rule, and ask the product owner about any you cannot fill.
5. Collapse rules whose outcome does not depend on a condition ("don't care").

## Why testers like it
Gaps in the table are gaps in the requirements. Building the table often finds bugs before any code runs.

## Tip
Each remaining column becomes at least one test case. Name tests after the rule number so failures map back to the table.
