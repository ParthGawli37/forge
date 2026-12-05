/**
 * Achievements are earned on the server (GET /progress, ADR 0019); the browser only adds an icon
 * and remembers which badges it has already celebrated, so each one is celebrated once.
 */
import type { IconName } from '../../components/Icon'

export type Achievement = {
  id: string
  title: string
  detail: string
  earned: boolean
  current: number
  target: number
}

const ICONS: Record<string, IconName> = {
  launch: 'folder',
  'first-case': 'plus',
  'ready-5': 'bolt',
  proven: 'trophy',
  'risk-tamer': 'trophy',
  'ready-25': 'trophy',
  'streak-3': 'flame',
  'streak-7': 'flame',
}

export function achievementIcon(id: string): IconName {
  return ICONS[id] ?? 'trophy'
}

/** "3 of 5" for a badge in progress, "Earned" once it is done. */
export function achievementProgress(a: Achievement): string {
  return a.earned ? 'Earned' : `${a.current} of ${a.target}`
}

/** Earned achievements the user has not been shown yet. */
export function newlyEarned<T extends Pick<Achievement, 'id' | 'earned'>>(list: T[], seen: ReadonlySet<string>): T[] {
  return list.filter((x) => x.earned && !seen.has(x.id))
}
