import { describe, expect, it } from 'vitest'
import { fuzzyScore } from './fuzzy'

describe('fuzzyScore', () => {
  it('matches subsequences case-insensitively and rejects others', () => {
    expect(fuzzyScore('chk', 'Checkout')).toBeGreaterThan(0)
    expect(fuzzyScore('xyz', 'Checkout')).toBe(-1)
  })
  it('ranks word starts and consecutive letters higher', () => {
    expect(fuzzyScore('new', 'New test case in Checkout')).toBeGreaterThan(fuzzyScore('new', 'Renew the plan'))
    expect(fuzzyScore('check', 'Checkout')).toBeGreaterThan(fuzzyScore('check', 'C h e c k'))
  })
  it('treats an empty query as a neutral match', () => {
    expect(fuzzyScore('  ', 'anything')).toBe(0)
  })
})
