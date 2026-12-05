/**
 * Pure, deterministic numbers behind the control center: totals, readiness, XP and missions.
 * Everything is derived from the workspace's own test cases, so it can be unit tested and it
 * never needs storage beyond the visit streak.
 */
export type Status = 'draft' | 'ready' | 'deprecated'
export type Priority = 'low' | 'medium' | 'high' | 'critical'
export type CaseLite = { status: Status; priority: Priority; steps: { action: string; expected: string }[] }
export type ProjectLite = { id: string; name: string }

export type ProjectStats = { id: string; name: string; ready: number; draft: number; deprecated: number; total: number }
export type WorkspaceStats = {
  projects: number
  cases: number
  ready: number
  draft: number
  deprecated: number
  steps: number
  /** ready / (all but deprecated), 0..1; 0 when there is nothing to run */
  readiness: number
  perProject: ProjectStats[]
  /** cases (not deprecated) whose every step has an expected result, and at least one step */
  wellFormed: number
  /** high or critical cases that are not deprecated */
  risky: number
  riskyReady: number
}

const active = (c: CaseLite) => c.status !== 'deprecated'
const wellFormed = (c: CaseLite) =>
  c.steps.length > 0 && c.steps.every((s) => s.action.trim() && s.expected.trim())
const isRisky = (c: CaseLite) => c.priority === 'high' || c.priority === 'critical'

export function aggregate(projects: ProjectLite[], casesByProject: Map<string, CaseLite[]>): WorkspaceStats {
  const perProject = projects.map((p) => {
    const cases = casesByProject.get(p.id) ?? []
    const count = (s: Status) => cases.filter((c) => c.status === s).length
    return { id: p.id, name: p.name, ready: count('ready'), draft: count('draft'), deprecated: count('deprecated'), total: cases.length }
  })
  const all = projects.flatMap((p) => casesByProject.get(p.id) ?? [])
  const live = all.filter(active)
  const ready = all.filter((c) => c.status === 'ready').length
  const risky = live.filter(isRisky)
  return {
    projects: projects.length,
    cases: all.length,
    ready,
    draft: all.filter((c) => c.status === 'draft').length,
    deprecated: all.filter((c) => c.status === 'deprecated').length,
    steps: all.reduce((n, c) => n + c.steps.length, 0),
    readiness: live.length ? ready / live.length : 0,
    perProject,
    wellFormed: live.filter(wellFormed).length,
    risky: risky.length,
    riskyReady: risky.filter((c) => c.status === 'ready').length,
  }
}

/** XP rewards finished, runnable work more than volume. */
export function xpFor(s: WorkspaceStats): number {
  return s.ready * 30 + s.draft * 10 + s.steps * 2 + s.projects * 20 + s.wellFormed * 5
}

const RANKS = ['Bug Spotter', 'Edge-Case Explorer', 'Regression Ranger', 'Quality Guardian', 'Test Architect', 'QA Legend']

/** Level n needs 50·n² XP in total: early levels come fast, later ones take real work. */
export function levelFor(xp: number) {
  const level = Math.floor(Math.sqrt(Math.max(0, xp) / 50)) + 1
  const floor = 50 * (level - 1) ** 2
  const next = 50 * level ** 2
  return {
    level,
    rank: RANKS[Math.min(RANKS.length - 1, Math.floor((level - 1) / 2))],
    progress: (xp - floor) / (next - floor),
    toNext: next - xp,
  }
}

export type Mission = { id: string; title: string; detail: string; progress: number; done: boolean }

const ratio = (n: number, d: number) => (d === 0 ? 0 : Math.min(1, n / d))

/** The next few goals, in the order a tester would naturally tackle them. */
export function missionsFor(s: WorkspaceStats): Mission[] {
  const m = (id: string, title: string, detail: string, progress: number): Mission => ({
    id, title, detail, progress, done: progress >= 1,
  })
  if (s.projects === 0) return [m('first-project', 'Create your first project', 'A project groups the test cases for one product or feature.', 0)]
  if (s.cases === 0) return [m('first-case', 'Write your first test case', 'Open a project and add a case with steps and expected results.', 0)]
  const live = s.cases - s.deprecated
  return [
    m('ship-ready', 'Get 80% of cases ready to run', `${s.ready} of ${live} ready`, ratio(s.readiness, 0.8)),
    m('expected', 'Every step has an expected result', `${s.wellFormed} of ${live} cases complete`, ratio(s.wellFormed, live)),
    m('risky', 'All high-risk cases ready', s.risky ? `${s.riskyReady} of ${s.risky} high or critical ready` : 'No high or critical cases yet', s.risky ? ratio(s.riskyReady, s.risky) : 1),
  ]
}

export type Streak = { last: string; count: number }

/** Consecutive days with a visit. `today` is a local YYYY-MM-DD date. */
export function nextStreak(prev: Streak | null, today: string): Streak {
  if (!prev) return { last: today, count: 1 }
  if (prev.last === today) return prev
  const gap = Math.round((Date.parse(today) - Date.parse(prev.last)) / 86_400_000)
  return { last: today, count: gap === 1 ? prev.count + 1 : 1 }
}

export type StrengthDraft = { title: string; preconditions: string; steps: { action: string; expected: string }[] }

/** Live feedback while writing a case: a 0..1 score, a label and the next things to fix. */
export function caseStrength(d: StrengthDraft) {
  const steps = d.steps.filter((s) => s.action.trim())
  const missingExpected = d.steps
    .map((s, i) => (s.action.trim() && !s.expected.trim() ? i + 1 : 0))
    .filter(Boolean)
  // Ordered by importance: the first unmet checks are the tips shown.
  const checks: [boolean, string][] = [
    [d.title.trim().length >= 8, 'Give it a descriptive title (8+ characters).'],
    [steps.length >= 1, 'Add at least one step.'],
    [steps.length > 0 && missingExpected.length === 0, missingExpected.length ? `Add an expected result to step ${missingExpected.join(', ')}.` : 'Each step needs an expected result.'],
    [d.preconditions.trim().length > 0, 'Add preconditions so anyone can set up the test.'],
    [steps.length >= 2, 'Break the flow into two or more steps.'],
  ]
  const passed = checks.filter(([ok]) => ok).length
  const score = passed / checks.length
  const label = score === 1 ? 'Rock solid' : score >= 0.6 ? 'Solid' : score >= 0.4 ? 'Taking shape' : 'Just started'
  return { score, label, tips: checks.filter(([ok]) => !ok).map(([, tip]) => tip) }
}
