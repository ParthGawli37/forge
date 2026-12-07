#!/usr/bin/env bash
# Smoke test for the production stack (compose.prod.yml) running on plain http.
# Usage: scripts/smoke-prod.sh [base_url]   (default http://localhost:8088)
# Checks: health through Caddy, SPA headers and fallback, the API's own headers, a sign-up with
# the session cookie, a project created under the CSRF header, and that a direct client cannot
# fake its IP with X-Forwarded-For (the login limit still counts the real peer).
set -euo pipefail

BASE="${1:-http://localhost:8088}"
JAR="$(mktemp)"
trap 'rm -f "$JAR"' EXIT
fail() { echo "FAIL: $*" >&2; exit 1; }

for _ in $(seq 1 60); do
  if curl -fsS "$BASE/api/v1/health" >/dev/null 2>&1; then break; fi
  sleep 2
done
curl -fsS "$BASE/api/v1/health" | grep -q '"status":"ok"' || fail "health is not ok"
echo "ok: health through Caddy"

headers="$(curl -fsS -D - -o /dev/null "$BASE/")"
grep -qi "^content-security-policy: default-src 'self'; script-src 'self'" <<<"$headers" || fail "SPA CSP missing"
grep -qi '^x-content-type-options: nosniff' <<<"$headers" || fail "nosniff missing"
grep -qi '^server:' <<<"$headers" && fail "Server header leaks"
curl -fsS "$BASE/w/anything/projects" | grep -q '<div id="root">' || fail "SPA fallback missing"
curl -fsS -D - -o /dev/null "$BASE/sw.js" | grep -qi '^cache-control: no-cache' || fail "sw.js must not be cached"
echo "ok: SPA headers, fallback and service worker caching"

api_headers="$(curl -sS -D - -o /dev/null "$BASE/api/v1/auth/me")"
grep -q ' 401' <<<"$api_headers" || fail "anonymous /auth/me should be 401"
grep -qi '^x-content-type-options: nosniff' <<<"$api_headers" || fail "API nosniff missing"
curl -sS -o /dev/null -w '%{http_code}' "$BASE/api/docs" | grep -q '404' || fail "API docs must be hidden in production"
echo "ok: API headers, docs hidden"

email="smoke-$(date +%s)-$RANDOM@example.com"
code="$(curl -sS -o /dev/null -w '%{http_code}' -c "$JAR" -H 'content-type: application/json' \
  -H 'x-forge-csrf: 1' -d "{\"email\":\"$email\",\"password\":\"correct horse battery staple\",\"display_name\":\"Smoke\"}" \
  "$BASE/api/v1/auth/register")"
[ "$code" = 201 ] || fail "register returned $code"
ws="$(curl -fsS -b "$JAR" "$BASE/api/v1/auth/me" | python3 -c 'import json,sys; print(json.load(sys.stdin)["workspaces"][0]["id"])')"
code="$(curl -sS -o /dev/null -w '%{http_code}' -b "$JAR" -H 'content-type: application/json' \
  -d '{"name":"Smoke"}' "$BASE/api/v1/w/$ws/projects")"
[ "$code" = 403 ] || fail "POST without the CSRF header returned $code, expected 403"
code="$(curl -sS -o /dev/null -w '%{http_code}' -b "$JAR" -H 'content-type: application/json' \
  -H 'x-forge-csrf: 1' -d '{"name":"Smoke"}' "$BASE/api/v1/w/$ws/projects")"
[ "$code" = 201 ] || fail "create project returned $code"
echo "ok: register, session cookie, CSRF, project created (migrations and runtime role work)"

# Chrome on Windows in India still sends the legacy name; the slim image must resolve it.
code="$(curl -sS -o /dev/null -w '%{http_code}' -b "$JAR" "$BASE/api/v1/w/$ws/progress?tz=Asia/Calcutta")"
[ "$code" = 200 ] || fail "progress with the legacy time zone Asia/Calcutta returned $code"
echo "ok: legacy time zone names resolve in the image"

# 20 failed logins per IP per 5 minutes. A client rotating X-Forwarded-For must still be limited.
last=""
for i in $(seq 1 21); do
  last="$(curl -sS -o /dev/null -w '%{http_code}' -H 'content-type: application/json' -H 'x-forge-csrf: 1' \
    -H "X-Forwarded-For: 203.0.113.$i" -d "{\"email\":\"nobody$i@example.com\",\"password\":\"wrong password here\"}" \
    "$BASE/api/v1/auth/login")"
done
[ "$last" = 429 ] || fail "spoofed X-Forwarded-For bypassed the login limit (last status $last)"
echo "ok: X-Forwarded-For from clients is not trusted"
echo "smoke test passed"
