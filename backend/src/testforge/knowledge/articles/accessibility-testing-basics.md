---
title: Accessibility testing basics
tags: accessibility,non-functional
aliases: accessibility testing,accessibility,a11y,wcag
---
Accessibility testing checks that people with disabilities can use the product, including people using screen readers, keyboards only or zoom.

## Quick checks anyone can do
- Keyboard only: can you reach and use every control with Tab, Enter and Space? Is focus visible?
- Zoom to 200% and use a phone-sized screen: nothing is cut off or overlapping.
- Images have meaningful alternative text; decorative images are hidden from screen readers.
- Form fields have labels; errors are announced in text, not only by colour.
- Colour contrast meets WCAG AA (4.5:1 for normal text).

## Tools
Automated checkers find about a third of issues. Always add manual keyboard and screen reader checks.

## Standard
WCAG 2.2 level AA is the usual target.
