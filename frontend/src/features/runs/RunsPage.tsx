import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { useMe } from '../auth/useMe'
import { allowed, EFFECT_TEXT, LEVEL_TEXT, type AutonomyLevel } from './autonomyLevels'
import { AutonomyLimit, AutonomyPicker } from './Autonomy'
import { isLive, useRunEvents } from './useRunEvents'

type Control = 'pause' | 'resume' | 'cancel' | 'retry'

const STATUS: Record<string, string> = {
  queued: 'Queued',
  running: 'Running',
  paused: 'Paused',
  awaiting_approval: 'Waiting for your approval',
  succeeded: 'Done',
  failed: 'Failed',
  rejected: 'Rejected',
  cancelled: 'Cancelled',
  pending: 'Pending',
  skipped: 'Skipped',
}

/** Agent runs: FORGE plans a task and runs it at the autonomy level the person chose, within the
 * workspace's limit; the runtime decides which steps wait for approval (ADR 0033). */
export function RunsPage() {
  const { workspaceId = '' } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const ws = { workspace_id: workspaceId }
  const runs = useQuery({
    queryKey: queryKeys.runs(workspaceId),
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/runs', { params: { path: ws } })),
  })
  const projects = useQuery({
    queryKey: queryKeys.projects(workspaceId),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/projects', { params: { path: ws } })),
  })
  const [project, setProject] = useState('')
  const [field, setField] = useState('Quantity')
  const [min, setMin] = useState('1')
  const [max, setMax] = useState('10')
  const me = useMe()
  const current = me.data?.workspaces.find((w) => w.id === workspaceId)
  const cap = current?.max_autonomy ?? 'assist'
  const [chosen, setAutonomy] = useState<AutonomyLevel>('supervised')
  // If an owner lowers the limit, the choice follows it down.
  const autonomy: AutonomyLevel = allowed(chosen, cap) ? chosen : (cap as AutonomyLevel)
  const start = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/runs', {
          params: { path: ws },
          body: {
            task: 'boundary_test_cases',
            params: { project: project || projects.data?.items[0]?.name || '', field, min, max },
            autonomy,
          },
        }),
      ),
    onSuccess: async (run) => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.runs(workspaceId) })
      await navigate(`/w/${workspaceId}/runs/${run.id}`)
    },
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    start.mutate()
  }

  return (
    <section>
      <h1>Runs</h1>
      <p className="muted">
        FORGE plans the task and runs it in the background, so you can leave this page. You choose how
        much it may do on its own; anything final always waits for you, and you can pause or cancel a
        run at any time.
      </p>
      <form onSubmit={submit} aria-labelledby="new-run">
        <h2 id="new-run">Plan boundary test cases</h2>
        <div className="row">
          <label>
            Project
            <select value={project} onChange={(e) => setProject(e.target.value)}>
              {projects.data?.items.map((p) => (
                <option key={p.id} value={p.name}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            Field <input value={field} onChange={(e) => setField(e.target.value)} required maxLength={60} />
          </label>
          <label>
            Minimum <input inputMode="decimal" value={min} onChange={(e) => setMin(e.target.value)} required />
          </label>
          <label>
            Maximum <input inputMode="decimal" value={max} onChange={(e) => setMax(e.target.value)} required />
          </label>
        </div>
        <AutonomyPicker value={autonomy} onChange={setAutonomy} cap={cap} />
        <button type="submit" disabled={start.isPending || !projects.data?.items.length}>
          Plan run
        </button>
        {projects.data?.items.length === 0 && <p className="muted">Create a project first.</p>}
        <ErrorNote error={start.error} />
      </form>
      {current?.role === 'owner' && <AutonomyLimit workspaceId={workspaceId} cap={cap} />}
      <h2>Recent runs</h2>
      <ErrorNote error={runs.error} />
      {runs.data?.length === 0 && <p className="muted">No runs yet. You can also ask the assistant.</p>}
      <ul className="list">
        {runs.data?.map((r) => (
          <li key={r.id}>
            <Link to={`/w/${workspaceId}/runs/${r.id}`}>{r.title}</Link>{' '}
            <span className="muted">
              · {STATUS[r.status] ?? r.status} · {LEVEL_TEXT[r.autonomy as AutonomyLevel]?.label ?? r.autonomy}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

export function RunPage() {
  const { workspaceId = '', runId = '' } = useParams()
  const queryClient = useQueryClient()
  const path = { workspace_id: workspaceId, run_id: runId }
  const key = queryKeys.run(workspaceId, runId)
  const run = useQuery({
    queryKey: key,
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/runs/{run_id}', { params: { path } })),
    // Live events refresh the run; polling is the fallback where streams are unavailable.
    refetchInterval: (query) => (isLive(query.state.data?.status) ? 3000 : false),
  })
  const live = isLive(run.data?.status)
  useRunEvents(workspaceId, runId, live)
  const control = useMutation({
    mutationFn: async (action: Control) => {
      const options = { params: { path } }
      switch (action) {
        case 'pause':
          return unwrap(await api.POST('/api/v1/w/{workspace_id}/runs/{run_id}/pause', options))
        case 'resume':
          return unwrap(await api.POST('/api/v1/w/{workspace_id}/runs/{run_id}/resume', options))
        case 'cancel':
          return unwrap(await api.POST('/api/v1/w/{workspace_id}/runs/{run_id}/cancel', options))
        case 'retry':
          return unwrap(await api.POST('/api/v1/w/{workspace_id}/runs/{run_id}/retry', options))
      }
    },
    onSuccess: async (updated) => {
      queryClient.setQueryData(key, updated)
      await queryClient.invalidateQueries({ queryKey: queryKeys.runs(workspaceId) })
    },
  })
  const decide = useMutation({
    mutationFn: async (approve: boolean) =>
      unwrap(
        approve
          ? await api.POST('/api/v1/w/{workspace_id}/runs/{run_id}/approve', { params: { path } })
          : await api.POST('/api/v1/w/{workspace_id}/runs/{run_id}/reject', { params: { path } }),
      ),
    onSuccess: async (updated) => {
      queryClient.setQueryData(key, updated)
      // Approving queues the run; the worker runs the step and live events bring the result.
      await queryClient.invalidateQueries({ queryKey: queryKeys.runs(workspaceId) })
    },
  })
  const data = run.data
  const pending = data?.approvals.find((a) => a.status === 'pending')
  const done = data?.steps.filter((s) => s.status === 'succeeded').length ?? 0
  const total = data?.steps.length ?? 0
  const settled = ['succeeded', 'failed', 'rejected', 'cancelled'].includes(data?.status ?? '')
  const busy = control.isPending || decide.isPending
  return (
    <section>
      <p>
        <Link to={`/w/${workspaceId}/runs`}>← Runs</Link>
      </p>
      <ErrorNote error={run.error ?? decide.error ?? control.error} />
      {data && (
        <>
          <h1>{data.title}</h1>
          <p role="status" aria-label="Run status">
            {STATUS[data.status] ?? data.status}
            {data.error && `: ${data.error}`}
          </p>
          <p className="muted">
            Mode: {LEVEL_TEXT[data.autonomy as AutonomyLevel]?.label ?? data.autonomy}.{' '}
            {LEVEL_TEXT[data.autonomy as AutonomyLevel]?.help}
          </p>
          <div className="run-progress">
            <progress max={total || 1} value={done} aria-label="Steps done">
              {done} of {total}
            </progress>
            <span>
              {done} of {total} steps
              {data.current_activity && !settled && <> · {data.current_activity}</>}
              {data.control === 'pause' && ' · pausing after this step'}
              {data.control === 'cancel' && ' · cancelling after this step'}
            </span>
          </div>
          <div className="row" aria-label="Run controls">
            {(data.status === 'queued' || data.status === 'running') && !data.control && (
              <button type="button" className="secondary" onClick={() => control.mutate('pause')} disabled={busy}>
                Pause
              </button>
            )}
            {data.status === 'paused' && (
              <button type="button" onClick={() => control.mutate('resume')} disabled={busy}>
                Resume
              </button>
            )}
            {data.status === 'failed' && (
              <button type="button" onClick={() => control.mutate('retry')} disabled={busy}>
                Retry from the failed step
              </button>
            )}
            {!settled && data.control !== 'cancel' && (
              <button type="button" className="secondary" onClick={() => control.mutate('cancel')} disabled={busy}>
                Cancel run
              </button>
            )}
          </div>
          <h2>Plan</h2>
          <ol>
            {data.steps.map((s) => (
              <li key={s.ordinal}>
                {s.summary ?? s.tool} <span className="muted">· {STATUS[s.status] ?? s.status}</span>
                <span className="muted"> · {EFFECT_TEXT[s.effect] ?? s.effect}</span>
              </li>
            ))}
          </ol>
          {pending && (
            <div aria-labelledby="approval-title">
              <h2 id="approval-title">Approval needed</h2>
              <pre className="preview">
                {pending.preview}
              </pre>
              <div className="row">
                <button type="button" onClick={() => decide.mutate(true)} disabled={busy}>
                  Approve
                </button>
                <button type="button" onClick={() => decide.mutate(false)} disabled={busy}>
                  Reject
                </button>
              </div>
            </div>
          )}
          <h2>Audit trail</h2>
          <ul className="list">
            {data.audit.map((e, i) => (
              <li key={e.seq ?? i}>
                {e.action} <span className="muted">· {new Date(e.created_at).toLocaleString()}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
