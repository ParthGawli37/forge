import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { api, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'

/** Lists the workspace's projects and creates new ones. */
export function ProjectsPage() {
  const { workspaceId = '' } = useParams()
  const queryClient = useQueryClient()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')

  const projects = useQuery({
    queryKey: queryKeys.projects(workspaceId),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/projects', {
          params: { path: { workspace_id: workspaceId } },
        }),
      ),
  })

  const create = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/projects', {
          params: { path: { workspace_id: workspaceId } },
          body: { name: name.trim(), description: description.trim() },
        }),
      ),
    onSuccess: async () => {
      setName('')
      setDescription('')
      await queryClient.invalidateQueries({ queryKey: queryKeys.projects(workspaceId) })
    },
  })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (name.trim()) create.mutate()
  }

  return (
    <section>
      <h1>Projects</h1>
      <form className="card inline-form" onSubmit={submit} aria-label="New project">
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
      <ul className="list">
        {projects.data?.items.map((p) => (
          <li key={p.id} className="card">
            <Link to={`/w/${workspaceId}/projects/${p.id}`}>{p.name}</Link>
            {p.description && <p className="muted">{p.description}</p>}
          </li>
        ))}
      </ul>
    </section>
  )
}
