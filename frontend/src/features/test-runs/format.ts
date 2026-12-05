import type { Schemas } from '../../api/client'

type Counts = Schemas['CountsRead']

export function percent(rate: number | null | undefined): string {
  return rate == null ? '–' : `${Math.round(rate * 100)}%`
}

export function countsLine(c: Counts): string {
  return `${c.executed} of ${c.total} run · ${c.passed} passed · ${c.failed} failed · ${c.blocked} blocked · ${c.skipped} skipped`
}
