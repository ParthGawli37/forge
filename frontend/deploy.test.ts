// @vitest-environment node
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { CSP, SPA_HEADERS } from './vite.config.ts'

const caddyfile = readFileSync(new URL('./Caddyfile', import.meta.url), 'utf8')

describe('production web server config', () => {
  it('sends the same SPA headers that the end-to-end tests run under', () => {
    for (const [name, value] of Object.entries({ ...SPA_HEADERS, 'Content-Security-Policy': CSP })) {
      expect(caddyfile).toContain(`${name} "${value}"`)
    }
  })

  it('proxies the API on the same origin and never caches the service worker', () => {
    expect(caddyfile).toMatch(/handle \/api\/\* \{\s+reverse_proxy api:8000/)
    expect(caddyfile).toMatch(/@shell path \/sw\.js[^\n]*\n\s+header @shell Cache-Control "no-cache"/)
  })
})
