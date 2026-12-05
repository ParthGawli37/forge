import { describe, expect, it } from 'vitest'
import { designQuality, generateInsights, readiness, riskMatrix, suiteCoverage, type InsightCase } from './insights'

const ok = [{ action: 'do', expected: 'done' }]
const c = (p: string, status: InsightCase['status'], priority: InsightCase['priority'], suite: string | null = 'Smoke', steps = ok): InsightCase => ({
  projectId: p, projectName: p, suiteName: suite, status, priority, steps,
})

describe('riskMatrix', () => {
  it('counts priority × status and names where the exposure is', () => {
    const r = riskMatrix([c('Checkout', 'draft', 'critical'), c('Checkout', 'draft', 'high'), c('Search', 'ready', 'high'), c('Search', 'draft', 'low')])
    expect(r.rows).toEqual(['Critical', 'High', 'Medium', 'Low'])
    expect(r.values[0]).toEqual([0, 1, 0]) // critical: 1 draft
    expect(r.values[1]).toEqual([1, 1, 0]) // high: 1 ready, 1 draft
    expect(r.headline).toBe('2 high-risk cases not ready yet, most of them in Checkout.')
    expect(r.severity).toBeCloseTo(2 / 3)
  })
  it('praises full coverage of risky cases', () => {
    expect(riskMatrix([c('A', 'ready', 'critical')]).headline).toBe('Every high and critical case is ready to run.')
  })
})

describe('suiteCoverage', () => {
  it('builds project × suite columns with a No suite bucket and flags unsorted cases', () => {
    const s = suiteCoverage([c('A', 'ready', 'low', 'Smoke'), c('A', 'ready', 'low', 'Regression'), c('B', 'ready', 'low', null)])
    expect(s.series.map((x) => x.label)).toEqual(['Smoke', 'Regression', 'No suite'])
    expect(s.values).toEqual([[1, 1, 0], [0, 0, 1]])
    expect(s.headline).toBe('1 case has no suite, so they are easy to miss in a regression run.')
  })
})

describe('readiness and quality', () => {
  it('compares projects by readiness', () => {
    const r = readiness([c('A', 'ready', 'low'), c('A', 'ready', 'low'), c('B', 'draft', 'low'), c('B', 'ready', 'low')])
    expect(r.headline).toBe('A leads at 100% ready; B is at 50%.')
  })
  it('finds steps without expected results and cases without steps', () => {
    const q = designQuality([c('A', 'draft', 'low', 'S', [{ action: 'x', expected: '' }]), c('A', 'draft', 'low', 'S', []), c('A', 'ready', 'low')])
    expect(q.values).toEqual([[1, 1, 1]])
    expect(q.headline).toBe('1 case has steps without an expected result; 1 case has no steps.')
  })
})

describe('generateInsights', () => {
  it('returns nothing for an empty workspace', () => {
    expect(generateInsights([])).toEqual([])
  })
  it('puts the most urgent finding first, so the dashboard changes with the data', () => {
    const risky = generateInsights([c('A', 'draft', 'critical'), c('A', 'draft', 'high')])
    expect(risky[0].id).toBe('risk')
    const unsorted = generateInsights([c('A', 'ready', 'low', null), c('A', 'ready', 'low', null)])
    expect(unsorted[0].id).toBe('suites')
  })
})
