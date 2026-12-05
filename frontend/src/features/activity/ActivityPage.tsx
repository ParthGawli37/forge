import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useParams } from 'react-router'
import { api, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { formatMinutes, localDate, localTimeZone } from './time'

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

  const progress = useQuery({
    queryKey: queryKeys.progress(workspaceId, tz),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/progress', { params: { path: ws, query: { tz } } })),
  })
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

  return (
    <section>
      <h1>Activity</h1>
      <p className="muted">Your QA work, counted automatically. Log extra time if you like.</p>
      <ErrorNote error={progress.error ?? events.error ?? summary.error} />

      {p && (
        <section aria-labelledby="my-progress">
          <h2 id="my-progress">Your progress</h2>
          <p>
            <strong>Level {p.level}</strong> · {p.rank} · {p.xp} XP · {p.streak}-day streak
          </p>
          <label>
            {p.next_level_xp - p.xp} XP to level {p.level + 1}
            <progress
              max={p.next_level_xp - p.level_xp}
              value={p.xp - p.level_xp}
              style={{ display: 'block', width: '100%', maxWidth: '24rem' }}
            />
          </label>
          <h3>Achievements</h3>
          <ul className="list" aria-label="Achievements">
            {p.achievements.map((a) => (
              <li key={a.id}>
                <span aria-hidden="true">{a.earned ? '★' : '☆'}</span> <strong>{a.title}</strong>{' '}
                <span className="muted">
                  · {a.earned ? 'Earned' : `${a.current} of ${a.target}`} · {a.detail}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      <h2>Team activity</h2>
      <div className="row">
        <label style={{ minWidth: 0, maxWidth: '100%' }}>
          Person
          <select value={person} onChange={(e) => setPerson(e.target.value)} style={{ maxWidth: '100%' }}>
            <option value="">Everyone</option>
            {members.data?.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.display_name}
              </option>
            ))}
          </select>
        </label>
        <label style={{ minWidth: 0, maxWidth: '100%' }}>
          Project
          <select value={project} onChange={(e) => setProject(e.target.value)} style={{ maxWidth: '100%' }}>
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
          <p>
            {summary.data.total_events} actions · {summary.data.total_xp} XP ·{' '}
            {formatMinutes(summary.data.total_minutes)} logged
          </p>
          <div style={{ overflowX: 'auto' }}>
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
                    <td>
                      <meter min={0} max={maxXp} value={d.xp} aria-label={`${d.xp} XP`} /> {d.xp}
                    </td>
                    <td>{d.minutes ? formatMinutes(d.minutes) : '–'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      <h3>Timeline</h3>
      {events.data?.length === 0 && <p className="muted">Nothing yet. Create a project or a test case.</p>}
      <ol className="list" aria-label="Timeline">
        {events.data?.map((e) => (
          <li key={e.id}>
            <span className="muted">{KIND[e.kind] ?? e.kind}</span> {e.title}
            {e.xp > 0 && <strong> +{e.xp} XP</strong>}{' '}
            <span className="muted">
              · {names.get(e.user_id) ?? 'Someone'}
              {e.project_id && projectNames.has(e.project_id) && ` · ${projectNames.get(e.project_id)}`} ·{' '}
              <time dateTime={e.occurred_at}>{new Date(e.occurred_at).toLocaleString()}</time>
            </span>
          </li>
        ))}
      </ol>

      <form onSubmit={submit} aria-labelledby="log-time">
        <h2 id="log-time">Log time</h2>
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
          <label style={{ minWidth: 0, maxWidth: '100%' }}>
            Category
            <select value={category} onChange={(e) => setCategory(e.target.value)} style={{ maxWidth: '100%' }}>
              {categories.data?.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </label>
          <label style={{ minWidth: 0, maxWidth: '100%' }}>
            Project
            <select value={logProject} onChange={(e) => setLogProject(e.target.value)} style={{ maxWidth: '100%' }}>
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
  )
}
