import { useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { queryKeys } from '../../api/queryKeys'

/** Statuses a worker is still acting on: the page follows these live (ADR 0032). */
export const LIVE_STATUSES = ['queued', 'running']

export function isLive(status: string | undefined) {
  return status !== undefined && LIVE_STATUSES.includes(status)
}

/**
 * Follows a run while the worker acts on it. The server sends Server-Sent Events from the run's
 * audit log; every event refetches the run, so the page shows one source of truth (the run API)
 * and the stream only says "something changed". When the run stops being live the stream is
 * closed, and when the run has finished, the rest of the workspace is refreshed too, because a
 * finished step may have written anything (for example new test cases).
 */
export function useRunEvents(workspaceId: string, runId: string, live: boolean) {
  const queryClient = useQueryClient()
  useEffect(() => {
    if (!live || typeof EventSource === 'undefined') return
    const key = queryKeys.run(workspaceId, runId)
    const source = new EventSource(`/api/v1/w/${workspaceId}/runs/${runId}/events`)
    const refresh = () => void queryClient.invalidateQueries({ queryKey: key })
    source.addEventListener('audit', refresh)
    source.addEventListener('run', (event) => {
      const status = (JSON.parse((event as MessageEvent<string>).data) as { status: string }).status
      if (!isLive(status)) {
        source.close()
        void queryClient.invalidateQueries({ queryKey: ['w', workspaceId] })
      } else {
        refresh()
      }
    })
    return () => source.close()
  }, [live, queryClient, runId, workspaceId])
}
