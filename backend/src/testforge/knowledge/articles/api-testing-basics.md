---
title: API testing basics
tags: api,technical
aliases: api testing,rest api testing,api tests
---
API testing checks a service directly through its interface, without the UI. It is faster and more precise than testing through screens.

## What to check
- Status codes: 200, 201, 400, 401, 403, 404, 409, 422, 500 used correctly.
- Response body: fields, types, values, error format.
- Validation: missing fields, wrong types, too long, boundary values.
- Authentication and authorisation: no token, expired token, another user's data.
- Idempotency: repeating a PUT or DELETE is safe.
- Performance: response time for typical calls.

## Tips
- Test authorisation per object: can user A read user B's order by changing the id?
- Keep tests independent: each creates its own data.
- Check headers too, such as content type and caching rules.
