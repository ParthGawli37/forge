import { useMemo, useRef, type CSSProperties } from 'react'
import { useNavigate, useParams } from 'react-router'
import { ErrorNote } from '../../components/ErrorNote'
import { useReducedMotion } from '../../components/fx/motion'
import { Icon } from '../../components/Icon'
import { isLiteDevice, tiltFor, useHudMode } from '../hud/hudMode'
import { RadialMenu, type RadialAction } from '../hud/RadialMenu'
import { useShell } from '../workspaces/shellContext'
import { useMe } from '../auth/useMe'
import { ProjectsPanel } from '../projects/ProjectsPage'
import { QuickStart } from '../quickstart/QuickStart'
import { Kpi } from './Kpi'
import { ReadinessRing } from './ReadinessRing'
import { generateInsights } from './insights'
import { InsightPanel } from './InsightPanel'
import { achievementIcon, achievementProgress } from './achievements'
import { missionsFor } from './stats'
import { useAchievements } from './useAchievements'
import { useProgress } from '../activity/useProgress'
import { useWorkspaceStats } from './useWorkspaceStats'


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
  const { stats, error, projects, insightCases } = useWorkspaceStats(workspaceId)
  const insightSig = JSON.stringify(insightCases)
  // eslint-disable-next-line react-hooks/exhaustive-deps -- regenerate only when the cases change
  const insights = useMemo(() => generateInsights(insightCases), [insightSig])
  const navigate = useNavigate()
  const shell = useShell()
  const [hud, setHud] = useHudMode()
  const reduced = useReducedMotion()
  const lite = useMemo(() => isLiteDevice(), [])
  const stage = useRef<HTMLDivElement>(null)
  const tilt = hud && !lite && !reduced
  const firstProject = projects.data?.items[0]
  const actions: RadialAction[] = [
    ...(firstProject
      ? [{ label: `New case in ${firstProject.name}`, icon: 'plus' as const, run: () => void navigate(`/w/${workspaceId}/projects/${firstProject.id}/cases/new`) }]
      : []),
    { label: 'Capture a bug', icon: 'camera', run: shell.startCapture },
    { label: 'Ask the assistant', icon: 'chat', run: () => void navigate(`/w/${workspaceId}/assistant`) },
    { label: 'All projects', icon: 'folder', run: () => void navigate(`/w/${workspaceId}/projects`) },
    { label: 'Search everything', icon: 'search', run: shell.openPalette },
  ]
  // XP, level, streak and badges come from the server, computed from recorded work (ADR 0019)
  const progress = useProgress(workspaceId)
  const p = progress.data
  const xp = p?.xp ?? 0
  const levelSpan = p ? Math.max(1, p.next_level_xp - p.level_xp) : 1
  const levelProgress = p ? Math.min(1, Math.max(0, (p.xp - p.level_xp) / levelSpan)) : 0
  const missions = missionsFor(stats)
  const achievements = useAchievements(me.data?.id ?? 'anon', p?.achievements)
  const earnedCount = achievements.filter((a) => a.earned).length

  return (
    <section className={['dash', hud && 'hud', hud && (lite || reduced) && 'hud-lite'].filter(Boolean).join(' ')}>
      <header className="hero">
        <div>
          <p className="eyebrow">Mission control</p>
          <h1>
            {greeting()}, {me.data?.display_name ?? 'tester'}
          </h1>
          <p>{heroLine(stats.ready, stats.draft)}</p>
        </div>
        <div className="hero-side">
        <button type="button" className="secondary hud-toggle" aria-pressed={hud} onClick={() => setHud(!hud)}>
          <Icon name="hud" /> HUD mode {hud ? 'on' : 'off'}
        </button>
        <div className="hero-badge">
          <span className="hero-level" aria-hidden="true">
            <span>{p?.level ?? '–'}</span>
          </span>
          <div>
            <p className="hero-rank">{p?.rank ?? 'Loading progress…'}</p>
            {p && <p className="muted">Level {p.level} · {p.xp} XP</p>}
            {p && p.streak > 0 && (
              <p className="streak" title="Days in a row with real QA work">
                <Icon name="flame" /> {p.streak}-day streak
              </p>
            )}
          </div>
        </div>
        </div>
      </header>
      <ErrorNote error={error} />
      <QuickStart />

      <div
        className="dash-stage"
        ref={stage}
        onPointerMove={(e) => {
          if (!tilt || e.pointerType !== 'mouse' || !stage.current) return
          const r = stage.current.getBoundingClientRect()
          const { rx, ry } = tiltFor(e.clientX - r.left, e.clientY - r.top, r.width, r.height, 3)
          stage.current.style.setProperty('--rx', `${rx}deg`)
          stage.current.style.setProperty('--ry', `${ry}deg`)
        }}
        onPointerLeave={() => {
          stage.current?.style.setProperty('--rx', '0deg')
          stage.current?.style.setProperty('--ry', '0deg')
        }}
      >
      {hud && <div className="hud-scan" aria-hidden="true" />}
      <div className="kpis stagger">
        <Kpi label="Test cases" value={stats.cases} note={`across ${stats.projects} project${stats.projects === 1 ? '' : 's'}`} />
        <Kpi label="Ready to run" value={stats.ready} note={`${Math.round(stats.readiness * 100)}% of active cases`} tone="lime" />
        <Kpi label="Drafts in progress" value={stats.draft} note={`${stats.steps} steps written`} tone="amber" />
        <Kpi label="XP" value={xp} note={p ? `Level ${p.level} · ${p.rank}` : 'Loading…'} tone="violet" />
      </div>

      <div className="dash-grid">
        <div className="panel chart-panel">
          <InsightPanel insights={insights} />
        </div>

        <div className="side-stack">
          <div className="panel">
            <h2>Release readiness</h2>
            <div className="ring-row">
              <ReadinessRing value={stats.readiness} />
              <div className="level">
                {p ? (
                  <>
                    <p className="muted">
                      Level {p.level} <strong>{p.rank}</strong>
                    </p>
                    <div className="meter" role="progressbar" aria-label="Progress to next level" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(levelProgress * 100)}>
                      <i style={{ '--p': levelProgress } as CSSProperties} />
                    </div>
                    <p className="hint">{p.next_level_xp - p.xp} XP to level {p.level + 1}. Making cases ready earns the most.</p>
                  </>
                ) : (
                  <p className="hint">{progress.isError ? 'Progress is unavailable right now.' : 'Loading progress…'}</p>
                )}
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
          <div className="panel">
            <h2>
              Achievements <span className="muted achievement-count">{earnedCount} of {achievements.length}</span>
            </h2>
            <ul className="achievements">
              {achievements.map((a) => (
                <li key={a.id} className={a.earned ? 'achievement earned' : 'achievement'} title={a.detail}>
                  <span className="achievement-icon" aria-hidden="true">
                    <Icon name={achievementIcon(a.id)} />
                  </span>
                  <span>
                    <strong>{a.title}</strong>
                    <span className="visually-hidden">{a.earned ? ', earned' : ', locked'}</span>
                    <span className="hint">
                      {a.detail} {!a.earned && a.target > 1 && <span className="achievement-progress">{achievementProgress(a)}</span>}
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </div>

      </div>

      <ProjectsPanel heading="h2" />
      {hud && <RadialMenu actions={actions} />}
    </section>
  )
}
