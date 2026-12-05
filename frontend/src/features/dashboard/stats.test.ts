import { describe, expect, it } from 'vitest'
import { aggregate, caseStrength, missionsFor, type CaseLite } from './stats'

const step = (expected = 'ok') => ({ action: 'do', expected })
const c = (status: CaseLite['status'], priority: CaseLite['priority'] = 'medium', steps = [step()]): CaseLite => ({
  status, priority, steps,
})

describe('aggregate', () => {
  it('counts statuses per project and overall, ignoring deprecated in readiness', () => {
    const s = aggregate(
      [{ id: 'a', name: 'A' }, { id: 'b', name: 'B' }],
      new Map([
        ['a', [c('ready', 'high'), c('draft', 'critical', [step('')]), c('deprecated')]],
        ['b', [c('ready')]],
      ]),
    )
    expect(s).toMatchObject({ projects: 2, cases: 4, ready: 2, draft: 1, deprecated: 1, steps: 4, wellFormed: 2, risky: 2, riskyReady: 1 })
    expect(s.readiness).toBeCloseTo(2 / 3)
    expect(s.perProject[0]).toEqual({ id: 'a', name: 'A', ready: 1, draft: 1, deprecated: 1, total: 3 })
    expect(s.perProject[1].total).toBe(1)
  })

  it('reports zero readiness for an empty workspace instead of NaN', () => {
    expect(aggregate([], new Map()).readiness).toBe(0)
  })
})

describe('missions', () => {
  it('guides a new user to create a project, then a case', () => {
    expect(missionsFor(aggregate([], new Map()))[0].id).toBe('first-project')
    expect(missionsFor(aggregate([{ id: 'a', name: 'A' }], new Map()))[0].id).toBe('first-case')
  })
  it('tracks progress towards readiness, completeness and risk coverage', () => {
    const s = aggregate([{ id: 'a', name: 'A' }], new Map([['a', [c('ready', 'high'), c('ready'), c('draft', 'low', [step('')])]]]))
    const [ship, expected, risky] = missionsFor(s)
    expect(ship.progress).toBeCloseTo(2 / 3 / 0.8)
    expect(expected).toMatchObject({ progress: 2 / 3, done: false })
    expect(risky).toMatchObject({ progress: 1, done: true })
  })
})

describe('caseStrength', () => {
  it('scores a complete case as rock solid', () => {
    const r = caseStrength({ title: 'Pay with a saved card', preconditions: 'Logged in', steps: [step(), step()] })
    expect(r).toEqual({ score: 1, label: 'Rock solid', tips: [] })
  })
  it('names the steps missing an expected result', () => {
    const r = caseStrength({ title: 'Pay', preconditions: '', steps: [step(), step(''), { action: '', expected: '' }] })
    expect(r.tips).toContain('Add an expected result to step 2.')
    expect(r.score).toBeLessThan(1)
  })
})
