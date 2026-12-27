export type PeriodId = 'today' | 'yesterday' | 'week'

export const PERIODS: { id: PeriodId; label: string }[] = [
  { id: 'today', label: 'Today' },
  { id: 'yesterday', label: 'Yesterday' },
  { id: 'week', label: 'Last 7 days' },
]

/** The period in the user's own time zone. Days start at local midnight, also across clock changes. */
export function periodRange(id: PeriodId, now = new Date()): { since: string; until: string } {
  const midnight = (offset: number) => new Date(now.getFullYear(), now.getMonth(), now.getDate() + offset)
  const [from, to] = id === 'today' ? [0, 1] : id === 'yesterday' ? [-1, 0] : [-6, 1]
  return { since: midnight(from).toISOString(), until: midnight(to).toISOString() }
}
