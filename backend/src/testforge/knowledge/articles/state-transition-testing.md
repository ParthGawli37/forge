---
title: State transition testing
tags: test-design,black-box,technique
aliases: state transition testing,state transition,state diagram
---
State transition testing models a system as states and the events that move it between them, then tests the transitions.

## When to use it
Use it for anything with a life cycle: orders, user accounts, workflows, defects, and screens with modes.

## Steps
1. Draw the states (Draft, Submitted, Approved, Rejected).
2. Draw the allowed transitions and the event that triggers each.
3. Write tests that cover every valid transition at least once (0-switch coverage).
4. Add tests for invalid transitions: approving a Draft should be refused.
5. For more depth, cover pairs of transitions in sequence (1-switch coverage).

## Example
A login locks after three failed attempts. States: Active, Locked. Tests: three failures lock the account; a correct password after two failures resets the counter; a locked account refuses even the right password.
