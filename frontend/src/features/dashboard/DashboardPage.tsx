import { lazy, Suspense, type CSSProperties } from 'react'
import { useParams } from 'react-router'
import { ErrorNote } from '../../components/ErrorNote'
import { Icon } from '../../components/Icon'
import { useMe } from '../auth/useMe'
import { ProjectsPanel } from '../projects/ProjectsPage'
import { Kpi } from './Kpi'
import { ReadinessRing } from './ReadinessRing'
import { levelFor, missionsFor, xpFor } from './stats'
import { useStreak } from './useStreak'
import { useWorkspaceStats } from './useWorkspaceStats'

// The 3D chart is its own chunk: the dashboard paints first, the chart streams in.
const Bars3D = lazy(() => import('./Bars3D'))

function greeting(now = new Date()) {
  const h = now.getHours()
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
}

function heroLine(ready: number, draft: number) {
  if (ready + draft === 0) return 'Your quality mission starts with one test case.'
  if (draft === 0) return `All ${ready} cases are ready. The release is in safe hands.`
  return `${ready} cases ready to run, ${draft} drafts waiting for you to finish them.`
}

/** Mission control: the workspace at a glance, with goals that make progress visible. */
export function DashboardPage() {
  const { workspaceId = '' } = useParams()
  const me = useMe()
  const { stats, error } = useWorkspaceStats(workspaceId)
  const streak = useStreak(me.data?.id ?? 'anon')
  const xp = xpFor(stats)
  const level = levelFor(xp)
  const missions = missionsFor(stats)

  return (
    <section>
      <header className="hero">
        <div>
          <p className="eyebrow">Mission control</p>
          <h1>
            {greeting()}, {me.data?.display_name ?? 'tester'}
          </h1>
          <p>{heroLine(stats.ready, stats.draft)}</p>
        </div>
        <div className="hero-badge">
          <span className="hero-level" aria-hidden="true">
            <span>{level.level}</span>
          </span>
          <div>
            <p className="hero-rank">{level.rank}</p>
            <p className="muted">Level {level.level} · {xp} XP</p>
            {streak > 0 && (
              <p className="streak" title="Days in a row you opened FORGE">
                <Icon name="flame" /> {streak}-day streak
              </p>
            )}
          </div>
        </div>
      </header>
      <ErrorNote error={error} />

      <div className="kpis stagger">
        <Kpi label="Test cases" value={stats.cases} note={`across ${stats.projects} project${stats.projects === 1 ? '' : 's'}`} />
        <Kpi label="Ready to run" value={stats.ready} note={`${Math.round(stats.readiness * 100)}% of active cases`} tone="lime" />
        <Kpi label="Drafts in progress" value={stats.draft} note={`${stats.steps} steps written`} tone="amber" />
        <Kpi label="XP" value={xp} note={`Level ${level.level} · ${level.rank}`} tone="violet" />
      </div>

      <div className="dash-grid">
        <div className="panel chart-panel">
          <div className="panel-head">
            <h2>Coverage in 3D</h2>
            <ul className="legend" aria-hidden="true">
              <li><i className="ready" /> Ready</li>
              <li><i className="draft" /> Draft</li>
              <li><i className="deprecated" /> Deprecated</li>
            </ul>
          </div>
          {stats.projects === 0 ? (
            <p className="empty">Create a project and its cases light up here as 3D bars.</p>
          ) : (
            <>
              <Suspense fallback={<div className="chart-wrap" />}>
                <Bars3D data={stats.perProject} describedBy="coverage-table" />
              </Suspense>
              <p className="hint">Drag, or focus and use the arrow keys, to rotate. Hover a bar for its count.</p>
            </>
          )}
          <div className="visually-hidden">
          <table id="coverage-table">
            <caption>Test cases by project and status</caption>
            <thead>
              <tr><th>Project</th><th>Ready</th><th>Draft</th><th>Deprecated</th></tr>
            </thead>
            <tbody>
              {stats.perProject.map((p) => (
                <tr key={p.id}><td>{p.name}</td><td>{p.ready}</td><td>{p.draft}</td><td>{p.deprecated}</td></tr>
              ))}
            </tbody>
          </table>
          </div>
        </div>

        <div className="side-stack">
          <div className="panel">
            <h2>Release readiness</h2>
            <div className="ring-row">
              <ReadinessRing value={stats.readiness} />
              <div className="level">
                <p className="muted">
                  Level {level.level} <strong>{level.rank}</strong>
                </p>
                <div className="meter" role="progressbar" aria-label="Progress to next level" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(level.progress * 100)}>
                  <i style={{ '--p': level.progress } as CSSProperties} />
                </div>
                <p className="hint">{level.toNext} XP to level {level.level + 1}. Ready cases earn the most.</p>
              </div>
            </div>
          </div>
          <div className="panel">
            <h2>
              <Icon name="trophy" /> Missions
            </h2>
            <ul className="missions">
              {missions.map((m) => (
                <li key={m.id} className={m.done ? 'mission done' : 'mission'}>
                  <div className="mission-top">
                    <span>{m.done ? `✓ ${m.title}` : m.title}</span>
                    <span>{Math.round(m.progress * 100)}%</span>
                  </div>
                  <div className="meter" role="progressbar" aria-label={m.title} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(m.progress * 100)}>
                    <i style={{ '--p': m.progress } as CSSProperties} />
                  </div>
                  <span className="hint">{m.detail}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>

      <ProjectsPanel heading="h2" />
    </section>
  )
}
