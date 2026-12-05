import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'

const STATUS: Record<string, string> = {
  running: 'Running',
  awaiting_approval: 'Waiting for your approval',
  succeeded: 'Done',
  failed: 'Failed',
  rejected: 'Rejected',
  cancelled: 'Cancelled',
  pending: 'Pending',
  skipped: 'Skipped',
}

/** Agent runs: FORGE plans a task, runs safe steps, and stops for approval before writing. */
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
  const start = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/runs', {
          params: { path: ws },
          body: {
            task: 'boundary_test_cases',
            params: { project: project || projects.data?.items[0]?.name || '', field, min, max },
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
        FORGE plans the task and runs the safe steps. Anything that changes your data waits for your
        approval.
      </p>
      <form onSubmit={submit} aria-labelledby="new-run">
        <h2 id="new-run">Plan boundary test cases</h2>
        <div className="row">
          <label style={{ minWidth: 0, maxWidth: '100%' }}>
            Project
            <select value={project} onChange={(e) => setProject(e.target.value)} style={{ maxWidth: '100%' }}>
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
          <button type="submit" disabled={start.isPending || !projects.data?.items.length}>
            Plan run
          </button>
        </div>
        {projects.data?.items.length === 0 && <p className="muted">Create a project first.</p>}
        <ErrorNote error={start.error} />
      </form>
      <h2>Recent runs</h2>
      <ErrorNote error={runs.error} />
      {runs.data?.length === 0 && <p className="muted">No runs yet. You can also ask the assistant.</p>}
      <ul className="list">
        {runs.data?.map((r) => (
          <li key={r.id}>
            <Link to={`/w/${workspaceId}/runs/${r.id}`}>{r.title}</Link>{' '}
            <span className="muted">· {STATUS[r.status] ?? r.status}</span>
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
      // An approved step may have written anything in the workspace (e.g. new test cases).
      await queryClient.invalidateQueries({ queryKey: ['w', workspaceId] })
    },
  })
  const data = run.data
  const pending = data?.approvals.find((a) => a.status === 'pending')
  return (
    <section>
      <p>
        <Link to={`/w/${workspaceId}/runs`}>← Runs</Link>
      </p>
      <ErrorNote error={run.error ?? decide.error} />
      {data && (
        <>
          <h1>{data.title}</h1>
          <p role="status" aria-label="Run status">
            {STATUS[data.status] ?? data.status}
            {data.error && `: ${data.error}`}
          </p>
          <h2>Plan</h2>
          <ol>
            {data.steps.map((s) => (
              <li key={s.ordinal}>
                {s.summary ?? s.tool} <span className="muted">· {STATUS[s.status] ?? s.status}</span>
                {s.writes && <span className="muted"> · changes data</span>}
              </li>
            ))}
          </ol>
          {pending && (
            <div aria-labelledby="approval-title">
              <h2 id="approval-title">Approval needed</h2>
              <pre className="preview" style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
                {pending.preview}
              </pre>
              <div className="row">
                <button type="button" onClick={() => decide.mutate(true)} disabled={decide.isPending}>
                  Approve
                </button>
                <button type="button" onClick={() => decide.mutate(false)} disabled={decide.isPending}>
                  Reject
                </button>
              </div>
            </div>
          )}
          <h2>Audit trail</h2>
          <ul className="list">
            {data.audit.map((e, i) => (
              <li key={i}>
                {e.action} <span className="muted">· {new Date(e.created_at).toLocaleString()}</span>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}
