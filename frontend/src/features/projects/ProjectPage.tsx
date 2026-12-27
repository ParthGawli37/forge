import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, unwrap, type Schemas } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { useFlakyTests } from '../flaky/useFlakyTests'

type StatusFilter = Schemas['TestCaseStatus'] | 'all'
const STATUSES: StatusFilter[] = ['all', 'draft', 'ready', 'deprecated']

/** One project: its suites, and its test cases filtered by status. */
export function ProjectPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [status, setStatus] = useState<StatusFilter>('all')
  const [suiteName, setSuiteName] = useState('')
  const path = { workspace_id: workspaceId, project_id: projectId }

  const project = useQuery({
    queryKey: queryKeys.project(workspaceId, projectId),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}', { params: { path } })),
  })
  const suites = useQuery({
    queryKey: queryKeys.suites(workspaceId, projectId),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}/suites', { params: { path } }),
      ),
  })
  const cases = useQuery({
    queryKey: queryKeys.testCases(workspaceId, projectId, status),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}/test-cases', {
          params: { path, query: status === 'all' ? {} : { status } },
        }),
      ),
  })

  const flaky = useFlakyTests(workspaceId, projectId)
  const flakyByCase = new Map(
    (flaky.data?.findings ?? [])
      .filter((f) => f.test_case_id && (f.verdict === 'flaky' || f.verdict === 'suspect'))
      .map((f) => [f.test_case_id, f]),
  )

  const addSuite = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/projects/{project_id}/suites', {
          params: { path },
          body: { name: suiteName.trim(), description: '' },
        }),
      ),
    onSuccess: async () => {
      setSuiteName('')
      await queryClient.invalidateQueries({ queryKey: queryKeys.suites(workspaceId, projectId) })
    },
  })

  const remove = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.DELETE('/api/v1/w/{workspace_id}/projects/{project_id}', { params: { path } }),
      ),
    onSuccess: async () => {
      queryClient.removeQueries({ queryKey: queryKeys.project(workspaceId, projectId) })
      await queryClient.invalidateQueries({ queryKey: queryKeys.projects(workspaceId) })
      await navigate(`/w/${workspaceId}`)
    },
  })

  if (project.isPending) return <p className="loading">Loading…</p>
  if (project.error) return <ErrorNote error={project.error} />

  const suiteNames = new Map(suites.data?.map((s) => [s.id, s.name]))
  const submitSuite = (event: FormEvent) => {
    event.preventDefault()
    if (suiteName.trim()) addSuite.mutate()
  }

  return (
    <section>
      <header className="page-head">
        <div>
          <p className="eyebrow">Project</p>
          <h1>{project.data.name}</h1>
          {project.data.description && <p className="muted">{project.data.description}</p>}
        </div>
        <button
          type="button"
          className="secondary"
          onClick={() => {
            if (window.confirm('Delete this project with all its test cases, defects and documents (every version)?')) remove.mutate()
          }}
        >
          Delete project
        </button>
      </header>
      <ErrorNote error={remove.error} />

      <h2>Suites</h2>
      <ul className="chips">
        {suites.data?.map((s) => <li key={s.id}>{s.name}</li>)}
        {suites.data?.length === 0 && <li className="muted">No suites</li>}
      </ul>
      <form className="inline-form" onSubmit={submitSuite} aria-label="New suite">
        <input
          aria-label="Suite name"
          placeholder="New suite"
          value={suiteName}
          onChange={(e) => setSuiteName(e.target.value)}
        />
        <button type="submit" disabled={addSuite.isPending}>
          Add suite
        </button>
      </form>
      <ErrorNote error={addSuite.error} />

      <div className="page-head">
        <h2>Test cases</h2>
        <div className="row">
          <Link className="button secondary" to={`/w/${workspaceId}/projects/${projectId}/test-runs`}>
            Test runs
          </Link>
          <Link className="button secondary" to={`/w/${workspaceId}/projects/${projectId}/defects`}>
            Defects
          </Link>
          <Link className="button secondary" to={`/w/${workspaceId}/projects/${projectId}/report`}>
            Report
          </Link>
          <Link className="button secondary" to={`/w/${workspaceId}/projects/${projectId}/flaky`}>
            Flaky tests{flaky.data && flaky.data.counts.flaky > 0 ? ` (${flaky.data.counts.flaky})` : ''}
          </Link>
          <Link className="button secondary" to={`/w/${workspaceId}/projects/${projectId}/documents`}>
            Documents
          </Link>
          <Link className="button secondary" to={`/w/${workspaceId}/projects/${projectId}/transfer`}>
            Import or export
          </Link>
          <Link className="button" to={`/w/${workspaceId}/projects/${projectId}/cases/new`}>
            New test case
          </Link>
        </div>
      </div>
      <label className="filter">
        Status
        <select value={status} onChange={(e) => setStatus(e.target.value as StatusFilter)}>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </label>
      <ErrorNote error={cases.error} />
      {cases.data?.items.length === 0 && <p className="empty">No test cases match.</p>}
      <table className="cases responsive-table">
        <thead>
          <tr>
            <th>Title</th>
            <th>Suite</th>
            <th>Priority</th>
            <th>Status</th>
            <th>Steps</th>
          </tr>
        </thead>
        <tbody>
          {cases.data?.items.map((c) => (
            <tr key={c.id}>
              <td data-label="Title" className="title-cell">
                <Link to={`/w/${workspaceId}/projects/${projectId}/cases/${c.id}`}>{c.title}</Link>
                {flakyByCase.has(c.id) && (
                  <Link
                    className={`verdict ${flakyByCase.get(c.id)?.verdict}`}
                    to={`/w/${workspaceId}/projects/${projectId}/flaky`}
                  >
                    {flakyByCase.get(c.id)?.verdict === 'flaky' ? 'Flaky' : 'Suspect'} · {flakyByCase.get(c.id)?.score}
                  </Link>
                )}
              </td>
              <td data-label="Suite">{c.suite_id ? (suiteNames.get(c.suite_id) ?? '—') : '—'}</td>
              <td data-label="Priority">
                <span className={`prio ${c.priority}`}>{c.priority}</span>
              </td>
              <td data-label="Status">
                <span className={`badge ${c.status}`}>{c.status}</span>
              </td>
              <td data-label="Steps">{c.steps.length}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}
