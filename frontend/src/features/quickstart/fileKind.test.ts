import { describe, expect, it } from 'vitest'
import { classifyFile, projectNameFrom } from './fileKind'
import { clearHandoff, handOff, handoffKey, peekHandoff } from './handoff'

const f = (name: string, size = 10) => ({ name, size })

describe('classifyFile', () => {
  it('routes spreadsheets to test cases and JSON to Playwright', () => {
    expect(classifyFile(f('cases.xlsx'))).toEqual({ ok: true, kind: 'cases' })
    expect(classifyFile(f('CASES.CSV'))).toEqual({ ok: true, kind: 'cases' })
    expect(classifyFile(f('results.json'))).toEqual({ ok: true, kind: 'playwright' })
  })

  it('explains files it cannot import', () => {
    const pdf = classifyFile(f('plan.pdf'))
    expect(pdf.ok).toBe(false)
    expect(!pdf.ok && pdf.message).toMatch(/not imported yet/)
    expect(!classifyFile(f('macro.xlsm')).ok && 'refused').toBe('refused')
    expect(classifyFile(f('notes'))).toMatchObject({ ok: false })
    expect(classifyFile(f('a.png'))).toMatchObject({ ok: false })
  })

  it('applies the server size limits and refuses empty files', () => {
    expect(classifyFile(f('big.csv', 5 * 1024 * 1024 + 1))).toMatchObject({ ok: false, message: expect.stringMatching(/5 MB/) })
    expect(classifyFile(f('ok.csv', 5 * 1024 * 1024))).toEqual({ ok: true, kind: 'cases' })
    expect(classifyFile(f('big.json', 20 * 1024 * 1024 + 1))).toMatchObject({ ok: false, message: expect.stringMatching(/20 MB/) })
    expect(classifyFile(f('empty.json', 0))).toEqual({ ok: false, message: 'This file is empty.' })
  })
})

describe('projectNameFrom', () => {
  it('turns a file name into a readable project name', () => {
    expect(projectNameFrom('checkout_regression-v2.xlsx')).toBe('checkout regression v2')
    expect(projectNameFrom('.csv')).toBe('csv')
    expect(projectNameFrom('___.json')).toBe('New project')
    expect(projectNameFrom(`${'a'.repeat(300)}.csv`)).toHaveLength(200)
  })
})

describe('handoff', () => {
  it('gives the file only to the page it was meant for, until that page clears it', () => {
    const file = new File(['x'], 'x.csv')
    handOff(handoffKey('cases', 'p1'), file)
    expect(peekHandoff(handoffKey('playwright', 'p1'))).toBeNull()
    expect(peekHandoff(handoffKey('cases', 'p2'))).toBeNull()
    expect(peekHandoff(handoffKey('cases', 'p1'))).toBe(file)
    clearHandoff(handoffKey('cases', 'p2'))
    expect(peekHandoff(handoffKey('cases', 'p1'))).toBe(file)
    clearHandoff(handoffKey('cases', 'p1'))
    expect(peekHandoff(handoffKey('cases', 'p1'))).toBeNull()
  })
})
