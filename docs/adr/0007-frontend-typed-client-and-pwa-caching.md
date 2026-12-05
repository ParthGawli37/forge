# ADR 0007: Frontend data layer, typed API client and PWA caching

- Status: Accepted
- Date: 2026-12-05

## Context

M7 adds the React PWA (PRD FR-10, criterion 10, plus screens for criterion 7). The UI must stay in
step with the API, must never show one workspace's data in another, and must be installable
without caching private data on the device.

## Decision

1. **Typed client generated from the backend.** `backend/scripts/export_openapi.py` writes
   `frontend/openapi.json`; `openapi-typescript` turns it into `src/api/schema.d.ts`; calls go
   through `openapi-fetch`. CI regenerates both files and fails on any diff.
2. **TypeScript pinned to 5.9.** `openapi-typescript` 7.13 crashes under TypeScript 7 (its
   `ts.factory` API is gone). Upgrade both together when a compatible release exists.
3. **Server state in TanStack Query.** Every workspace-owned query key starts with
   `['w', workspaceId]`; a unit test enforces it. Logout clears the whole cache.
4. **Auth stays in the cookie.** JavaScript never sees the session token. The client adds the
   CSRF header on every request. A 401 from `/auth/me` means "signed out", and the layout
   redirects to `/login`. 4xx errors are not retried.
5. **PWA caches only the app shell.** `vite-plugin-pwa` (generateSW) precaches built JS, CSS,
   HTML and icons. `/api/` is excluded from the navigation fallback and routed `NetworkOnly`.
   No offline editing in the MVP.

## Consequences

- An API change without regenerating types fails CI, not production.
- The app opens offline but shows "Could not reach the server" until the network returns.
- The TypeScript pin is listed in `TECHNICAL_DEBT.md`.

## Alternatives considered

- Hand-written fetch wrappers: drift silently from the API.
- Caching API responses for offline use: risks showing data after logout or across workspaces;
  needs a sync design that the MVP does not justify.
- Redux or Zustand for server data: duplicates what TanStack Query already does.
