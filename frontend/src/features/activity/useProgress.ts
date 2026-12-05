import { useQuery } from '@tanstack/react-query'
import { api, unwrap } from '../../api/client'
import type { components } from '../../api/schema'
import { queryKeys } from '../../api/queryKeys'
import { localTimeZone } from './time'

export type Progress = components['schemas']['ProgressRead']
export type ServerAchievement = components['schemas']['AchievementRead']

/**
 * XP, level, streak and achievements, computed by the server from real work (ADR 0019).
 * One query key, so the dashboard and the Activity page share the same answer.
 */
export function useProgress(workspaceId: string) {
  const tz = localTimeZone()
  return useQuery({
    queryKey: queryKeys.progress(workspaceId, tz),
    // any write in the workspace can change XP, so never show a cached answer after navigating
    staleTime: 0,
    refetchOnMount: 'always',
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/progress', {
          params: { path: { workspace_id: workspaceId }, query: { tz } },
        }),
      ),
  })
}
