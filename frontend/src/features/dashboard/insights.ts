/**
 * Generates the dashboard's charts from the workspace's own test cases. Nothing is fixed: each
 * generator looks at the data, builds a QA chart (risk matrix, suite coverage, readiness,
 * design quality, priority mix), writes a one-line finding, and scores how much it matters.
 * The dashboard shows the most important chart first. Deterministic and unit tested.
 * Run and defect charts join this list when those features land (M16, M17).
 */
import type { Priority, Status } from './stats'

export type RGB = [number, number, number]
export type InsightCase = {
  projectId: string
  projectName: string
  suiteName: string | null
  status: Status
  priority: Priority
  steps: { action: string; expected: string }[]
}
export type ChartSpec = {
  id: string
  title: string
  /** generated finding, one sentence */
  headline: string
  /** 0..1, how much this needs attention; charts are shown in this order */
  severity: number
  rows: string[]
  series: { label: string; color: RGB }[]
  /** values[row][series] */
  values: number[][]
}

const C = {
  lime: [163, 230, 53] as RGB, amber: [251, 191, 36] as RGB, slate: [100, 116, 139] as RGB,
  rose: [251, 113, 133] as RGB, cyan: [34, 211, 238] as RGB, violet: [167, 139, 250] as RGB,
}
const STATUS: { key: Status; label: string; color: RGB }[] = [
  { key: 'ready', label: 'Ready', color: C.lime },
  { key: 'draft', label: 'Draft', color: C.amber },
  { key: 'deprecated', label: 'Deprecated', color: C.slate },
]
const PRIORITY: { key: Priority; label: string; color: RGB }[] = [
  { key: 'critical', label: 'Critical', color: C.rose },
  { key: 'high', label: 'High', color: C.amber },
  { key: 'medium', label: 'Medium', color: C.cyan },
  { key: 'low', label: 'Low', color: C.slate },
]
const MAX_ROWS = 8
const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`
const pct = (x: number) => `${Math.round(x * 100)}%`

function byProject(cases: InsightCase[]) {
  const map = new Map<string, { name: string; cases: InsightCase[] }>()
  for (const c of cases) {
    const entry = map.get(c.projectId) ?? { name: c.projectName, cases: [] }
    entry.cases.push(c)
    map.set(c.projectId, entry)
  }
  return [...map.values()].sort((a, b) => b.cases.length - a.cases.length).slice(0, MAX_ROWS)
}
const live = (c: InsightCase) => c.status !== 'deprecated'
const risky = (c: InsightCase) => live(c) && (c.priority === 'critical' || c.priority === 'high')
const complete = (c: InsightCase) => c.steps.length > 0 && c.steps.every((s) => s.expected.trim())

export function riskMatrix(cases: InsightCase[]): ChartSpec {
  const values = PRIORITY.map((p) => STATUS.map((s) => cases.filter((c) => c.priority === p.key && c.status === s.key).length))
  const exposed = cases.filter((c) => risky(c) && c.status !== 'ready')
  const total = cases.filter(risky).length
  const worst = byProject(exposed)[0]
  const headline = exposed.length
    ? `${plural(exposed.length, 'high-risk case')} not ready yet${worst ? `, most of them in ${worst.name}` : ''}.`
    : total ? 'Every high and critical case is ready to run.' : 'No high or critical cases yet: mark what would hurt most if it broke.'
  return {
    id: 'risk', title: 'Risk matrix', headline,
    severity: total ? exposed.length / total : 0.35,
    rows: PRIORITY.map((p) => p.label), series: STATUS.map(({ label, color }) => ({ label, color })), values,
  }
}

export function suiteCoverage(cases: InsightCase[]): ChartSpec {
  const counts = new Map<string, number>()
  for (const c of cases) if (c.suiteName) counts.set(c.suiteName, (counts.get(c.suiteName) ?? 0) + 1)
  const top = [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 5).map(([n]) => n)
  const palette = [C.cyan, C.violet, C.lime, C.amber, C.rose]
  const series = [...top.map((label, i) => ({ label, color: palette[i] })), { label: 'No suite', color: C.slate }]
  const projects = byProject(cases)
  const values = projects.map((p) => [
    ...top.map((s) => p.cases.filter((c) => c.suiteName === s).length),
    p.cases.filter((c) => !c.suiteName || !top.includes(c.suiteName)).length,
  ])
  const unsorted = cases.filter((c) => !c.suiteName).length
  const headline = unsorted
    ? `${plural(unsorted, 'case')} ${unsorted === 1 ? 'has' : 'have'} no suite, so they are easy to miss in a regression run.`
    : top.length ? `Largest suite: ${top[0]} with ${plural(counts.get(top[0]) ?? 0, 'case')}.` : 'No suites yet.'
  return {
    id: 'suites', title: 'Suite coverage', headline,
    severity: cases.length ? (unsorted / cases.length) * 0.8 : 0,
    rows: projects.map((p) => p.name), series, values,
  }
}

export function readiness(cases: InsightCase[]): ChartSpec {
  const projects = byProject(cases)
  const rate = (cs: InsightCase[]) => {
    const l = cs.filter(live)
    return l.length ? l.filter((c) => c.status === 'ready').length / l.length : 0
  }
  const ranked = [...projects].sort((a, b) => rate(b.cases) - rate(a.cases))
  const overall = rate(cases)
  const headline = ranked.length > 1
    ? `${ranked[0].name} leads at ${pct(rate(ranked[0].cases))} ready; ${ranked[ranked.length - 1].name} is at ${pct(rate(ranked[ranked.length - 1].cases))}.`
    : ranked.length ? `${ranked[0].name} is ${pct(overall)} ready to run.` : 'No cases yet.'
  return {
    id: 'readiness', title: 'Release readiness by project', headline,
    severity: (1 - overall) * 0.7,
    rows: projects.map((p) => p.name), series: STATUS.map(({ label, color }) => ({ label, color })),
    values: projects.map((p) => STATUS.map((s) => p.cases.filter((c) => c.status === s.key).length)),
  }
}

export function designQuality(cases: InsightCase[]): ChartSpec {
  const projects = byProject(cases)
  const kind = (c: InsightCase) => (c.steps.length === 0 ? 2 : complete(c) ? 0 : 1)
  const values = projects.map((p) => [0, 1, 2].map((k) => p.cases.filter((c) => live(c) && kind(c) === k).length))
  const missing = cases.filter((c) => live(c) && kind(c) === 1).length
  const empty = cases.filter((c) => live(c) && kind(c) === 2).length
  const active = cases.filter(live).length
  const headline = missing + empty
    ? [missing && `${plural(missing, 'case')} ${missing === 1 ? 'has' : 'have'} steps without an expected result`, empty && `${plural(empty, 'case')} ${empty === 1 ? 'has' : 'have'} no steps`].filter(Boolean).join('; ') + '.'
    : 'Every active case has steps with expected results.'
  return {
    id: 'quality', title: 'Test design quality', headline,
    severity: active ? (missing + empty) / active : 0,
    rows: projects.map((p) => p.name),
    series: [{ label: 'Complete', color: C.lime }, { label: 'Missing expected', color: C.amber }, { label: 'No steps', color: C.rose }],
    values,
  }
}

export function priorityMix(cases: InsightCase[]): ChartSpec {
  const projects = byProject(cases)
  const critical = [...projects].sort((a, b) => b.cases.filter((c) => c.priority === 'critical').length - a.cases.filter((c) => c.priority === 'critical').length)[0]
  const n = critical ? critical.cases.filter((c) => c.priority === 'critical').length : 0
  return {
    id: 'priority', title: 'Priority mix', headline: n ? `${critical.name} carries the most critical cases (${n}).` : 'No critical cases yet.',
    severity: 0.15,
    rows: projects.map((p) => p.name), series: PRIORITY.map(({ label, color }) => ({ label, color })),
    values: projects.map((p) => PRIORITY.map((q) => p.cases.filter((c) => c.priority === q.key).length)),
  }
}

/** All charts that have something to show, most important first. */
export function generateInsights(cases: InsightCase[]): ChartSpec[] {
  if (cases.length === 0) return []
  return [riskMatrix(cases), suiteCoverage(cases), readiness(cases), designQuality(cases), priorityMix(cases)]
    .filter((c) => c.rows.length > 0)
    .sort((a, b) => b.severity - a.severity)
}
