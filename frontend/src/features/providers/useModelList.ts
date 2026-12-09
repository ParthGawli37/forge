import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, unwrap, type Schemas } from '../../api/client'

export type ModelOption = Schemas['ModelOption']

/** Keys shorter than this are still being typed; no provider issues one this short. */
const MIN_KEY = 8
const DEBOUNCE_MS = 600

function useDebounced<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms)
    return () => clearTimeout(timer)
  }, [value, ms])
  return settled
}

export type ModelListState =
  | { status: 'waiting' }
  | { status: 'loading' }
  | { status: 'ready'; models: ModelOption[] }
  | { status: 'failed'; reason: string }

/**
 * A provider's live model list (ADR 0039). The server calls the provider, so the key goes only
 * to FORGE's own API, as it does when the connection is saved. Waits for a key when the provider
 * needs one, and for typing to pause. Results are not kept once the form stops using them.
 */
export function useModelList(
  workspaceId: string,
  request: { kind: string; baseUrl: string | null; apiKey: string; needsKey: boolean } | null,
): ModelListState & { retry: () => void } {
  const settled = useDebounced(request, DEBOUNCE_MS)
  const canList = (r: typeof request) =>
    r !== null && r.kind !== '' && (!r.needsKey || r.apiKey.trim().length >= MIN_KEY)
  const ready = canList(settled)
  const query = useQuery({
    queryKey: ['w', workspaceId, 'providers', 'models', settled],
    queryFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/providers/models', {
          params: { path: { workspace_id: workspaceId } },
          body: { kind: settled?.kind ?? '', base_url: settled?.baseUrl || null, api_key: settled?.apiKey.trim() || null },
        }),
      ),
    enabled: ready,
    retry: false,
    gcTime: 0,
    staleTime: 5 * 60_000,
  })
  const retry = () => void query.refetch()
  // While typing, the request differs from the settled one: show loading rather than a stale list.
  if (!canList(request)) return { status: 'waiting', retry }
  const typing = JSON.stringify(request) !== JSON.stringify(settled)
  if (typing) return { status: 'loading', retry }
  // a background refetch keeps the list (and the model picked from it) on screen
  if (query.isFetching && !(query.data?.ok && !query.error)) return { status: 'loading', retry }
  if (query.error) {
    const reason = query.error instanceof Error ? query.error.message : 'The request failed.'
    return { status: 'failed', reason, retry }
  }
  if (query.data && !query.data.ok) return { status: 'failed', reason: query.data.error ?? 'The provider refused.', retry }
  if (query.data) return { status: 'ready', models: query.data.models, retry }
  return { status: 'waiting', retry }
}

/**
 * The model to save: what the owner chose, else the provider's suggested model when it is in the
 * live list, else the list's first model, else the suggestion (typed entry, nothing listed yet).
 */
export function pickModel(chosen: string | null, listing: ModelListState, suggested: string): string {
  if (chosen !== null) return chosen
  if (listing.status === 'ready' && listing.models.length > 0) {
    return listing.models.some((m) => m.id === suggested) ? suggested : listing.models[0].id
  }
  return suggested
}
