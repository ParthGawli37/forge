import { useQueries, useQuery } from '@tanstack/react-query'
import { api, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import type { InsightCase } from './insights'
import { aggregate, type CaseLite } from './stats'

export function useProjects(workspaceId: string) {
  return useQuery({
    queryKey: queryKeys.projects(workspaceId),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/projects', {
          params: { path: { workspace_id: workspaceId } },
        }),
      ),
  })
}

/**
 * Loads every project's test cases (first page, shared cache key with the project page) and
 * aggregates them. One request per project: fine for an MVP workspace; a server-side stats
 * endpoint replaces this when workspaces grow (docs/TECHNICAL_DEBT.md).
 */
export function useWorkspaceStats(workspaceId: string) {
  const projects = useProjects(workspaceId)
  const items = projects.data?.items ?? []
  const cases = useQueries({
    queries: items.map((p) => ({
      queryKey: queryKeys.testCases(workspaceId, p.id, 'all'),
      queryFn: async () =>
        unwrap(
          await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}/test-cases', {
            params: { path: { workspace_id: workspaceId, project_id: p.id }, query: {} },
          }),
        ),
    })),
  })
  const suites = useQueries({
    queries: items.map((p) => ({
      queryKey: queryKeys.suites(workspaceId, p.id),
      queryFn: async () =>
        unwrap(
          await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}/suites', {
            params: { path: { workspace_id: workspaceId, project_id: p.id } },
          }),
        ),
    })),
  })
  const byProject = new Map<string, CaseLite[]>()
  const insightCases: InsightCase[] = []
  items.forEach((p, i) => {
    const list = cases[i]?.data?.items ?? []
    byProject.set(p.id, list)
    const suiteName = new Map((suites[i]?.data ?? []).map((s) => [s.id, s.name]))
    for (const c of list) {
      insightCases.push({
        projectId: p.id,
        projectName: p.name,
        suiteName: c.suite_id ? (suiteName.get(c.suite_id) ?? null) : null,
        status: c.status,
        priority: c.priority,
        steps: c.steps,
      })
    }
  })
  return {
    projects,
    isPending: projects.isPending || cases.some((c) => c.isPending),
    error: projects.error ?? cases.find((c) => c.error)?.error ?? null,
    stats: aggregate(items, byProject),
    insightCases,
  }
}
