import { useQuery } from '@tanstack/react-query'
import { api, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'

/** A project's flaky test findings, scored on the server (ADR 0029). */
export function useFlakyTests(workspaceId: string, projectId: string) {
  return useQuery({
    queryKey: queryKeys.flaky(workspaceId, projectId),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}/flaky-tests', {
          params: { path: { workspace_id: workspaceId, project_id: projectId } },
        }),
      ),
  })
}
