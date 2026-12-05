/**
 * Achievements: badges earned from real work, derived from the same numbers as the dashboard.
 * Pure and deterministic; only which ones the user has already seen is kept (in the browser),
 * so a newly earned badge can be celebrated once.
 */
import type { WorkspaceStats } from './stats'

export type Achievement = { id: string; title: string; detail: string; earned: boolean; icon: 'bolt' | 'trophy' | 'flame' | 'plus' | 'folder' }

export function achievementsFor(s: WorkspaceStats, streak: number): Achievement[] {
  const live = s.cases - s.deprecated
  const a = (id: string, title: string, detail: string, earned: boolean, icon: Achievement['icon']): Achievement => ({ id, title, detail, earned, icon })
  return [
    a('launch', 'Mission launched', 'Create your first project.', s.projects >= 1, 'folder'),
    a('first-case', 'First test written', 'Write your first test case.', s.cases >= 1, 'plus'),
    a('ready-5', 'Ready for launch', 'Get 5 test cases ready to run.', s.ready >= 5, 'bolt'),
    a('proven', 'Every step proven', 'At least 5 active cases, all with an expected result for every step.', live >= 5 && s.wellFormed === live, 'trophy'),
    a('risk-tamer', 'Risk tamer', 'Every high and critical case is ready.', s.risky > 0 && s.riskyReady === s.risky, 'trophy'),
    a('ready-25', 'Release guardian', 'Get 25 test cases ready to run.', s.ready >= 25, 'trophy'),
    a('streak-3', 'On a roll', 'Open FORGE three days in a row.', streak >= 3, 'flame'),
    a('streak-7', 'Week warrior', 'Open FORGE seven days in a row.', streak >= 7, 'flame'),
  ]
}

/** Earned achievements the user has not been shown yet. */
export function newlyEarned(list: Achievement[], seen: ReadonlySet<string>): Achievement[] {
  return list.filter((x) => x.earned && !seen.has(x.id))
}
