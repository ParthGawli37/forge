---
title: BDD and Gherkin
tags: bdd,test-cases,collaboration
aliases: bdd,gherkin,behaviour driven development,behavior driven development,given when then
---
Behaviour-driven development (BDD) describes behaviour as examples that business people, developers and testers agree on. Gherkin is a common format for them.

## Gherkin structure
Feature: Refunds
  Scenario: Refund within 30 days
    Given a delivered order from 10 days ago
    When the customer requests a refund
    Then the refund is approved

## Writing good scenarios
- One behaviour per scenario.
- Use the language of the business, not of the UI ("requests a refund", not "clicks button #3").
- Keep Given steps to the minimum state needed.
- Use Scenario Outline with an Examples table for data variations.

## Benefits and costs
Shared understanding before coding is the main benefit. Automation of the steps is optional and costs maintenance.
