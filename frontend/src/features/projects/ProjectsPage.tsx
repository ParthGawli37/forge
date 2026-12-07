import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type CSSProperties, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { api, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { useFx } from '../../components/fx/fxContext'
import { useWorkspaceStats } from '../dashboard/useWorkspaceStats'
import { percent } from '../test-runs/format'
import { QuickStart } from '../quickstart/QuickStart'

/** The projects page: the same panel as on the dashboard, as the page's main heading. */
export function ProjectsPage() {
  return (
    <section>
      <ProjectsPanel heading="h1" quickStart />
    </section>
  )
}

/** Lists the workspace's projects as cards with their readiness, and creates new ones. */
export function ProjectsPanel({ heading: Heading, quickStart = false }: { heading: 'h1' | 'h2'; quickStart?: boolean }) {
  const { workspaceId = '' } = useParams()
  const queryClient = useQueryClient()
  const fx = useFx()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const { projects, stats } = useWorkspaceStats(workspaceId)
  const perProject = new Map(stats.perProject.map((p) => [p.id, p]))
  const overview = useQuery({
    queryKey: queryKeys.overview(workspaceId),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/reports/overview', { params: { path: { workspace_id: workspaceId } } })),
  })
  const health = new Map(overview.data?.map((o) => [o.project_id, o]))

  const create = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/projects', {
          params: { path: { workspace_id: workspaceId } },
          body: { name: name.trim(), description: description.trim() },
        }),
      ),
    onSuccess: async (created) => {
      setName('')
      setDescription('')
      fx.toast(`+20 XP · Project “${created.name}” is live`)
      await queryClient.invalidateQueries({ queryKey: queryKeys.projects(workspaceId) })
    },
  })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (name.trim()) create.mutate()
  }

  return (
    <>
      <Heading>Projects</Heading>
      {quickStart && <QuickStart />}
      <form className="panel inline-form" onSubmit={submit} aria-label="New project">
        <input
          aria-label="Project name"
          placeholder="Project name"
          value={name}
          maxLength={200}
          onChange={(e) => setName(e.target.value)}
          required
        />
        <input
          aria-label="Description"
          placeholder="Description (optional)"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
        <button type="submit" disabled={create.isPending}>
          Create project
        </button>
      </form>
      <ErrorNote error={create.error} />

      {projects.isPending && <p className="loading">Loading…</p>}
      <ErrorNote error={projects.error} />
      {projects.data && projects.data.items.length === 0 && (
        <p className="empty">No projects yet. Create the first one above.</p>
      )}
      <ul className="project-grid stagger">
        {projects.data?.items.map((p) => {
          const s = perProject.get(p.id)
          const live = s ? s.total - s.deprecated : 0
          const readiness = s && live ? s.ready / live : 0
          const h = health.get(p.id)
          return (
            <li key={p.id} className="panel project-card">
              <Link to={`/w/${workspaceId}/projects/${p.id}`}>{p.name}</Link>
              {p.description && <p className="muted">{p.description}</p>}
              <div
                className={readiness >= 0.8 ? 'meter good' : 'meter'}
                role="progressbar"
                aria-label={`${p.name} readiness`}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(readiness * 100)}
              >
                <i style={{ '--p': readiness } as CSSProperties} />
              </div>
              <div className="project-stats">
                <span>{s?.total ?? 0} cases</span>
                <span className="badge ready">{s?.ready ?? 0} ready</span>
                <span className="badge draft">{s?.draft ?? 0} draft</span>
              </div>
              {h && (
                <p className="muted">
                  {h.active_defects} active defect(s){h.critical_defects ? `, ${h.critical_defects} critical` : ''} ·{' '}
                  {h.last_pass_rate === null ? 'no completed run yet' : `last run ${percent(h.last_pass_rate)} passed`}
                </p>
              )}
              {h && h.flaky_tests > 0 && (
                <Link className="verdict flaky" to={`/w/${workspaceId}/projects/${p.id}/flaky`}>
                  {h.flaky_tests} flaky test{h.flaky_tests === 1 ? '' : 's'}
                </Link>
              )}
            </li>
          )
        })}
      </ul>
    </>
  )
}
