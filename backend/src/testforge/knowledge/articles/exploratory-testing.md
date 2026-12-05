---
title: Exploratory testing
tags: approach,manual
aliases: exploratory testing,session-based testing,test charter
---
Exploratory testing means designing and running tests at the same time, using what you learn to decide what to try next. It is structured, not random.

## Session-based approach
1. Write a charter: "Explore checkout with expired cards to discover how errors are reported."
2. Time-box the session, usually 60 to 90 minutes.
3. Take notes as you go: what you tried, what you saw, questions, bugs.
4. Debrief: share findings and decide on follow-up charters.

## Heuristics that help
- Change one thing at a time, then many at once.
- Interrupt flows: back button, refresh, two tabs, lost network.
- Try extremes: empty, huge, special characters, emoji.
- Follow the data: create something, then find every place it appears.

## When it shines
New features, unclear requirements, and areas where scripted tests keep passing but users still report problems.
