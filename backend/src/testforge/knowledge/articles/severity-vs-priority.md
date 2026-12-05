---
title: Defect severity vs priority
tags: defects,triage,basics
aliases: severity and priority,severity vs priority
---
Severity and priority are different questions, and confusing them is a common interview trap.

## Severity: how bad is the effect?
Set by the tester, based on impact on the system.
- Critical: crash, data loss, security hole, no workaround.
- Major: a main feature broken, workaround is painful.
- Minor: a feature misbehaves, easy workaround.
- Trivial: cosmetic.

## Priority: how soon must it be fixed?
Set with the product owner, based on business need.

## They can disagree
- High severity, low priority: a crash in a report used once a year by one admin.
- Low severity, high priority: the company name misspelled on the home page before a launch.

## Tip
State both in your bug report and give a one-line reason for each.
