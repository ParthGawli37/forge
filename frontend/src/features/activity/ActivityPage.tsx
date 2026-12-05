import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useParams } from 'react-router'
import { api, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import type { CSSProperties } from 'react'
import { Icon } from '../../components/Icon'
import { achievementIcon, achievementProgress } from '../dashboard/achievements'
import { formatMinutes, localDate, localTimeZone } from './time'
import { useProgress } from './useProgress'

/** Colour family for each kind of event on the timeline. */
const TONE: Record<string, string> = {
  'project.created': 'violet',
  'case.created': 'cyan',
  'case.updated': 'slate',
  'case.ready': 'lime',
  'case.complete': 'lime',
  'run.succeeded': 'amber',
  'approval.approved': 'amber',
}

const weekday = (day: string) =>
  new Date(`${day}T12:00:00`).toLocaleDateString(undefined, { weekday: 'short' })

const KIND: Record<string, string> = {
  'project.created': 'Project',
  'case.created': 'New case',
  'case.updated': 'Edit',
  'case.ready': 'Ready',
  'case.complete': 'Complete',
  'run.succeeded': 'Agent run',
  'approval.approved': 'Approval',
}

/**
 * QA activity: your progress (XP, level, streak, achievements), the team timeline with filters,
 * a 7-day summary, and an optional manual time log. XP is computed by the server from real work.
 */
export function ActivityPage() {
  const { workspaceId = '' } = useParams()
  const queryClient = useQueryClient()
  const tz = localTimeZone()
  const ws = { workspace_id: workspaceId }
  const [person, setPerson] = useState('')
  const [project, setProject] = useState('')
  const filters = { user_id: person || undefined, project_id: project || undefined }

  const progress = useProgress(workspaceId)
  const members = useQuery({
    queryKey: queryKeys.members(workspaceId),
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/members', { params: { path: ws } })),
  })
  const projects = useQuery({
    queryKey: queryKeys.projects(workspaceId),
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/projects', { params: { path: ws } })),
  })
  const events = useQuery({
    queryKey: queryKeys.activity(workspaceId, person, project),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/activity', { params: { path: ws, query: filters } })),
  })
  const summary = useQuery({
    queryKey: queryKeys.activitySummary(workspaceId, person, project, tz),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/activity/summary', {
          params: { path: ws, query: { ...filters, tz } },
        }),
      ),
  })
  const entries = useQuery({
    queryKey: queryKeys.timeEntries(workspaceId),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/time-entries', { params: { path: ws } })),
  })
  const categories = useQuery({
    queryKey: queryKeys.timeCategories(workspaceId),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/time-entries/categories', { params: { path: ws } })),
    staleTime: Infinity,
  })

  const [day, setDay] = useState(localDate())
  const [minutes, setMinutes] = useState('30')
  const [category, setCategory] = useState('')
  const [note, setNote] = useState('')
  const [logProject, setLogProject] = useState('')
  const refresh = () => queryClient.invalidateQueries({ queryKey: queryKeys.activityAll(workspaceId) })
  const log = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/time-entries', {
          params: { path: ws },
          body: {
            day,
            minutes: Number(minutes),
            category: category || categories.data?.[0] || 'other',
            note,
            project_id: logProject || null,
          },
        }),
      ),
    onSuccess: async () => {
      setNote('')
      await refresh()
    },
  })
  const remove = useMutation({
    mutationFn: async (entryId: string) => {
      const res = await api.DELETE('/api/v1/w/{workspace_id}/time-entries/{entry_id}', {
        params: { path: { ...ws, entry_id: entryId } },
      })
      if (res.error) throw res.error
    },
    onSuccess: refresh,
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    log.mutate()
  }

  const names = new Map(members.data?.map((m) => [m.user_id, m.display_name]) ?? [])
  const projectNames = new Map(projects.data?.items.map((p) => [p.id, p.name]) ?? [])
  const p = progress.data
  const maxXp = Math.max(1, ...(summary.data?.days.map((d) => d.xp) ?? [0]))

  const levelSpan = p ? Math.max(1, p.next_level_xp - p.level_xp) : 1
  const levelProgress = p ? Math.min(1, Math.max(0, (p.xp - p.level_xp) / levelSpan)) : 0

  return (
    <section className="activity">
      <header className="hero">
        <div>
          <p className="eyebrow">Your QA journey</p>
          <h1>Activity</h1>
          <p>Your QA work, counted automatically. Log extra time if you like.</p>
        </div>
        {p && (
          <div className="hero-badge">
            <span className="hero-level" aria-hidden="true">
              <span>{p.level}</span>
            </span>
            <div>
              <p className="hero-rank">{p.rank}</p>
              <p className="muted">{p.xp} XP earned</p>
              {p.streak > 0 && (
                <p className="streak" title="Days in a row with real QA work">
                  <Icon name="flame" /> {p.streak}-day streak
                </p>
              )}
            </div>
          </div>
        )}
      </header>
      <ErrorNote error={progress.error ?? events.error ?? summary.error} />

      {p && (
        <section className="panel" aria-labelledby="my-progress">
          <h2 id="my-progress">Your progress</h2>
          <p>
            <strong>Level {p.level}</strong> · {p.rank} · {p.xp} XP · {p.streak}-day streak
          </p>
          <div
            className="meter"
            role="progressbar"
            aria-label="Progress to next level"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={Math.round(levelProgress * 100)}
          >
            <i style={{ '--p': levelProgress } as CSSProperties} />
          </div>
          <p className="hint">
            {p.next_level_xp - p.xp} XP to level {p.level + 1}. Making a case ready earns 30 XP.
          </p>
          <h3>
            Achievements{' '}
            <span className="muted achievement-count">
              {p.achievements.filter((a) => a.earned).length} of {p.achievements.length}
            </span>
          </h3>
          <ul className="achievements" aria-label="Achievements">
            {p.achievements.map((a) => (
              <li key={a.id} className={a.earned ? 'achievement earned' : 'achievement'}>
                <span className="achievement-icon" aria-hidden="true">
                  <Icon name={achievementIcon(a.id)} />
                </span>
                <span>
                  <strong>{a.title}</strong>{' '}
                  <span className="achievement-progress">{achievementProgress(a)}</span>
                  <span className="hint">{a.detail}</span>
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <section className="panel" aria-labelledby="team-activity">
        <h2 id="team-activity">Team activity</h2>
        <div className="row">
          <label>
            Person
            <select value={person} onChange={(e) => setPerson(e.target.value)}>
              <option value="">Everyone</option>
              {members.data?.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.display_name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Project
            <select value={project} onChange={(e) => setProject(e.target.value)}>
              <option value="">All projects</option>
              {projects.data?.items.map((pr) => (
                <option key={pr.id} value={pr.id}>
                  {pr.name}
                </option>
              ))}
            </select>
          </label>
        </div>

        {summary.data && (
          <>
            <h3>Last 7 days</h3>
            <div className="kpis">
              <div className="kpi">
                <span className="kpi-label">Actions</span>
                <strong className="kpi-value">{summary.data.total_events}</strong>
              </div>
              <div className="kpi tone-violet">
                <span className="kpi-label">XP</span>
                <strong className="kpi-value">{summary.data.total_xp}</strong>
              </div>
              <div className="kpi tone-amber">
                <span className="kpi-label">Time</span>
                <strong className="kpi-value">{formatMinutes(summary.data.total_minutes)} logged</strong>
              </div>
            </div>
            <div className="pulse" aria-hidden="true">
              {summary.data.days.map((d) => (
                <div key={d.day} className="pulse-day" title={`${d.day}: ${d.xp} XP`}>
                  <span className="pulse-value">{d.xp || ''}</span>
                  <span className="pulse-bar" style={{ '--p': d.xp / maxXp } as CSSProperties} />
                  <span className="pulse-label">{weekday(d.day)}</span>
                </div>
              ))}
            </div>
            <details className="pulse-table">
              <summary>Show the last 7 days as a table</summary>
              <div className="table-scroll">
                <table>
                  <caption className="muted">Per day, in {summary.data.time_zone}</caption>
                  <thead>
                    <tr>
                      <th scope="col">Day</th>
                      <th scope="col">Actions</th>
                      <th scope="col">XP</th>
                      <th scope="col">Time logged</th>
                    </tr>
                  </thead>
                  <tbody>
                    {summary.data.days.map((d) => (
                      <tr key={d.day}>
                        <th scope="row">{d.day}</th>
                        <td>{d.events}</td>
                        <td>{d.xp}</td>
                        <td>{d.minutes ? formatMinutes(d.minutes) : '–'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </>
        )}

        <h3>Timeline</h3>
        {events.data?.length === 0 && <p className="muted">Nothing yet. Create a project or a test case.</p>}
        <ol className="timeline" aria-label="Timeline">
          {events.data?.map((e) => (
            <li key={e.id} className={`tone-${TONE[e.kind] ?? 'slate'}`}>
              <span className="timeline-kind">{KIND[e.kind] ?? e.kind}</span>{' '}
              <span className="timeline-title">{e.title}</span>
              {e.xp > 0 && <strong className="timeline-xp"> +{e.xp} XP</strong>}{' '}
              <span className="muted timeline-meta">
                · {names.get(e.user_id) ?? 'Someone'}
                {e.project_id && projectNames.has(e.project_id) && ` · ${projectNames.get(e.project_id)}`} ·{' '}
                <time dateTime={e.occurred_at}>{new Date(e.occurred_at).toLocaleString()}</time>
              </span>
            </li>
          ))}
        </ol>
      </section>

      <section className="panel">
        <form onSubmit={submit} aria-labelledby="log-time">
          <h2 id="log-time">Log time</h2>
          <p className="hint">For work FORGE can't see, like exploratory sessions or meetings.</p>
          <div className="row">
            <label>
              Day <input type="date" value={day} onChange={(e) => setDay(e.target.value)} required />
            </label>
            <label>
              Minutes{' '}
              <input
                type="number"
                min={1}
                max={1440}
                value={minutes}
                onChange={(e) => setMinutes(e.target.value)}
                required
              />
            </label>
            <label>
              Category
              <select value={category} onChange={(e) => setCategory(e.target.value)}>
                {categories.data?.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Project
              <select value={logProject} onChange={(e) => setLogProject(e.target.value)}>
                <option value="">None</option>
                {projects.data?.items.map((pr) => (
                  <option key={pr.id} value={pr.id}>
                    {pr.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Note <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} />
            </label>
            <button type="submit" disabled={log.isPending}>
              Log time
            </button>
          </div>
          <ErrorNote error={log.error ?? remove.error} />
        </form>
        <h3>Your time log</h3>
        {entries.data?.length === 0 && <p className="muted">No time logged yet.</p>}
        <ul className="list" aria-label="Your time log">
          {entries.data?.map((t) => (
            <li key={t.id}>
              {t.day} · {formatMinutes(t.minutes)} · {t.category}
              {t.project_id && projectNames.has(t.project_id) && ` · ${projectNames.get(t.project_id)}`}
              {t.note && <span className="muted"> · {t.note}</span>}{' '}
              <button
                type="button"
                className="secondary"
                onClick={() => remove.mutate(t.id)}
                disabled={remove.isPending}
                aria-label={`Delete ${formatMinutes(t.minutes)} on ${t.day}`}
              >
                Delete
              </button>
            </li>
          ))}
        </ul>
      </section>
    </section>
  )
}
