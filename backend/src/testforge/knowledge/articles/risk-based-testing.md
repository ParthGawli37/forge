---
title: Risk-based testing
tags: planning,strategy
aliases: risk-based testing,risk based testing,risk analysis
---
Risk-based testing spends test effort where failure would hurt most and is most likely. It is how you decide what to test first when time is short.

## Scoring risk
For each feature or area, rate:
- Likelihood of failure (1 to 5): new code, complex logic, many changes, past defects.
- Impact of failure (1 to 5): money, safety, legal exposure, number of users affected.
Risk = likelihood x impact. Sort by risk.

## Using the scores
- High risk: deep testing, several techniques, early automation, exploratory sessions.
- Medium risk: main paths and key negative cases.
- Low risk: smoke checks only.

## Keep it honest
Revisit scores when something changes, and record why a score was chosen. Risk-based testing is a conversation with the team, not a spreadsheet you fill alone.
