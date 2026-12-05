---
title: Security testing basics
tags: security,non-functional
aliases: security testing,owasp,security
---
Security testing looks for ways the system could be misused. Testers do not need to be penetration testers to find important issues.

## High-value checks for any web app
- Access control: change ids in URLs and API calls to reach other users' data. This is the most common serious flaw.
- Authentication: weak password rules, no rate limiting, sessions that never expire, logout that does not end the session.
- Input handling: special characters, scripts in text fields (cross-site scripting), quotes and SQL fragments that could cause SQL injection, very long inputs.
- Error messages that leak stack traces or reveal whether an account exists.
- Sensitive data in URLs, logs or the browser cache.

## Reference
The OWASP Top 10 lists the most common web application risks and is a good study guide.

## Rule
Only test systems you are authorised to test.
