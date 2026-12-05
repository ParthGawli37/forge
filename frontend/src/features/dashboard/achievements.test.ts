import { describe, expect, it } from 'vitest'
import { achievementsFor, newlyEarned } from './achievements'
import { aggregate, type CaseLite } from './stats'

const c = (status: CaseLite['status'], priority: CaseLite['priority'] = 'medium'): CaseLite => ({
  status, priority, steps: [{ action: 'do', expected: 'done' }],
})
const earned = (cases: CaseLite[], streak = 0) =>
  achievementsFor(aggregate([{ id: 'a', name: 'A' }], new Map([['a', cases]])), streak).filter((x) => x.earned).map((x) => x.id)

describe('achievementsFor', () => {
  it('earns nothing in an empty workspace', () => {
    expect(achievementsFor(aggregate([], new Map()), 0).filter((x) => x.earned)).toEqual([])
  })
  it('rewards real progress, not volume', () => {
    expect(earned([c('draft'), c('draft'), c('draft'), c('draft'), c('draft')])).toEqual(['launch', 'first-case', 'proven'])
    expect(earned(Array.from({ length: 5 }, () => c('ready', 'high')), 3)).toEqual([
      'launch', 'first-case', 'ready-5', 'proven', 'risk-tamer', 'streak-3',
    ])
  })
  it('reports only badges not seen before', () => {
    const list = achievementsFor(aggregate([{ id: 'a', name: 'A' }], new Map([['a', [c('ready')]]])), 0)
    expect(newlyEarned(list, new Set(['launch'])).map((x) => x.id)).toEqual(['first-case'])
  })
})
