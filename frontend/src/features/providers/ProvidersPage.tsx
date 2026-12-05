import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useParams } from 'react-router'
import { api, unwrap, type Schemas } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'

type Connection = Schemas['ConnectionRead']

/**
 * Bring-your-own-key models. FORGE answers with its own engine first; a connected model answers
 * what FORGE can't. Owners manage connections; everyone can try one. Keys are never shown again.
 */
export function ProvidersPage() {
  const { workspaceId = '' } = useParams()
  const queryClient = useQueryClient()
  const ws = { workspace_id: workspaceId }
  const list = useQuery({
    queryKey: queryKeys.providers(workspaceId),
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/providers', { params: { path: ws } })),
  })
  const kinds = useQuery({
    queryKey: queryKeys.providerKinds(workspaceId),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/providers/kinds', { params: { path: ws } })),
    staleTime: Infinity,
  })
  const usage = useQuery({
    queryKey: queryKeys.providerUsage(workspaceId),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/providers/usage', { params: { path: ws } })),
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: queryKeys.providers(workspaceId) })

  const [kind, setKind] = useState('')
  const chosen = kinds.data?.find((k) => k.id === (kind || kinds.data?.[0]?.id))
  const [label, setLabel] = useState('')
  const [model, setModel] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [isDefault, setIsDefault] = useState(true)
  const add = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/providers', {
          params: { path: ws },
          body: {
            kind: chosen?.id ?? '',
            label: label || chosen?.label || '',
            model: model || chosen?.example_model || '',
            api_key: apiKey || null,
            base_url: chosen?.base_url_editable ? baseUrl || chosen.base_url || null : null,
            is_default: isDefault,
          },
        }),
      ),
    onSuccess: async () => {
      setApiKey('')
      setLabel('')
      setModel('')
      await refresh()
    },
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    add.mutate()
  }

  const data = list.data
  return (
    <section>
      <h1>Models</h1>
      <p className="muted">
        FORGE answers with its own engine first. Connect a model with your own key, or a local one
        such as Ollama, and it answers the questions FORGE can't. Replies from a model are labelled.
      </p>
      <ErrorNote error={list.error} />
      {data && !data.keys_can_be_saved && (
        <p role="note">
          This server has no encryption key yet, so API keys can't be saved. Local models without a key
          still work. An administrator sets PROVIDER_KEYS_ENCRYPTION_KEY (see the deployment guide).
        </p>
      )}

      <h2>Connections</h2>
      {data?.connections.length === 0 && <p className="muted">No models connected. FORGE uses its own engine.</p>}
      <ul className="list" aria-label="Connections">
        {data?.connections.map((c) => (
          <ConnectionItem
            key={c.id}
            workspaceId={workspaceId}
            connection={c}
            canManage={data.can_manage}
            onChange={refresh}
          />
        ))}
      </ul>

      {data?.can_manage && (
        <form onSubmit={submit} aria-labelledby="add-model">
          <h2 id="add-model">Connect a model</h2>
          <div className="row">
            <label style={{ minWidth: 0, maxWidth: '100%' }}>
              Provider
              <select
                value={chosen?.id ?? ''}
                onChange={(e) => {
                  setKind(e.target.value)
                  setModel('')
                  setBaseUrl('')
                }}
                style={{ maxWidth: '100%' }}
              >
                {kinds.data?.map((k) => (
                  <option key={k.id} value={k.id}>
                    {k.label}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Name <input value={label} placeholder={chosen?.label} onChange={(e) => setLabel(e.target.value)} maxLength={80} />
            </label>
            <label>
              Model{' '}
              <input
                value={model}
                placeholder={chosen?.example_model || 'model id'}
                onChange={(e) => setModel(e.target.value)}
                maxLength={200}
                required={!chosen?.example_model}
              />
            </label>
            {chosen?.base_url_editable && (
              <label>
                Server address{' '}
                <input
                  value={baseUrl}
                  placeholder={chosen.base_url || 'http://localhost:1234/v1'}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  maxLength={500}
                  required={!chosen.base_url}
                />
              </label>
            )}
            <label>
              API key{chosen?.needs_key ? '' : ' (optional)'}{' '}
              <input
                type="password"
                autoComplete="off"
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                maxLength={500}
                required={chosen?.needs_key}
              />
            </label>
            <label>
              <input type="checkbox" checked={isDefault} onChange={(e) => setIsDefault(e.target.checked)} /> Use for
              questions FORGE can't answer
            </label>
            <button type="submit" disabled={add.isPending || !chosen}>
              Connect
            </button>
          </div>
          <p className="muted">The key is encrypted on the server and never shown again; only its last four characters are.</p>
          <ErrorNote error={add.error} />
        </form>
      )}

      <h2>Usage, last 30 days</h2>
      {usage.data?.length === 0 && <p className="muted">No model calls yet.</p>}
      {!!usage.data?.length && (
        <div style={{ overflowX: 'auto' }}>
          <table>
            <thead>
              <tr>
                <th scope="col">Provider</th>
                <th scope="col">Model</th>
                <th scope="col">Calls</th>
                <th scope="col">Failed</th>
                <th scope="col">Tokens in / out</th>
              </tr>
            </thead>
            <tbody>
              {usage.data.map((u) => (
                <tr key={`${u.provider}-${u.model}`}>
                  <td>{u.provider}</td>
                  <th scope="row">{u.model}</th>
                  <td>{u.calls}</td>
                  <td>{u.failures}</td>
                  <td>
                    {u.input_tokens} / {u.output_tokens}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function ConnectionItem({
  workspaceId,
  connection: c,
  canManage,
  onChange,
}: {
  workspaceId: string
  connection: Connection
  canManage: boolean
  onChange: () => Promise<void>
}) {
  const queryClient = useQueryClient()
  const path = { workspace_id: workspaceId, connection_id: c.id }
  const [prompt, setPrompt] = useState('In one sentence, what is boundary value analysis?')
  const [models, setModels] = useState<string[] | null>(null)
  const check = useMutation({
    mutationFn: async () =>
      unwrap(await api.POST('/api/v1/w/{workspace_id}/providers/{connection_id}/check', { params: { path } })),
    onSuccess: async (result) => {
      setModels(result.models)
      await onChange()
    },
  })
  const update = useMutation({
    mutationFn: async (body: Schemas['ConnectionUpdate']) =>
      unwrap(await api.PATCH('/api/v1/w/{workspace_id}/providers/{connection_id}', { params: { path }, body })),
    onSuccess: onChange,
  })
  const remove = useMutation({
    mutationFn: async () => {
      const res = await api.DELETE('/api/v1/w/{workspace_id}/providers/{connection_id}', { params: { path } })
      if (res.error) throw res.error
    },
    onSuccess: onChange,
  })
  const attempt = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/providers/{connection_id}/try', {
          params: { path },
          body: { prompt },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.providerUsage(workspaceId) }),
  })
  const status = c.last_status === 'ok' ? 'Connected' : c.last_status === 'failed' ? 'Failed' : 'Not checked'
  return (
    <li>
      <strong>{c.label}</strong>{' '}
      <span className="muted">
        · {c.kind} · {c.model}
        {c.has_key && ` · key ${c.key_hint}`}
        {c.is_default && ' · used for the assistant'}
        {!c.enabled && ' · turned off'} · {status}
      </span>
      {c.last_error && <p className="muted">{c.last_error}</p>}
      {models && <p className="muted">Models available: {models.slice(0, 12).join(', ') || 'none listed'}</p>}
      <div className="row">
        {canManage && (
          <>
            <button type="button" className="secondary" onClick={() => check.mutate()} disabled={check.isPending}>
              Check connection
            </button>
            {!c.is_default && (
              <button type="button" className="secondary" onClick={() => update.mutate({ is_default: true })}>
                Use for the assistant
              </button>
            )}
            <button type="button" className="secondary" onClick={() => update.mutate({ enabled: !c.enabled })}>
              {c.enabled ? 'Turn off' : 'Turn on'}
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => {
                if (window.confirm(`Remove ${c.label}? Its saved key is deleted.`)) remove.mutate()
              }}
            >
              Remove
            </button>
          </>
        )}
      </div>
      <form
        className="inline-form"
        aria-label={`Try ${c.label}`}
        onSubmit={(e) => {
          e.preventDefault()
          attempt.mutate()
        }}
      >
        <input aria-label={`Prompt for ${c.label}`} value={prompt} onChange={(e) => setPrompt(e.target.value)} maxLength={2000} />
        <button type="submit" disabled={attempt.isPending || !prompt.trim()}>
          Try it
        </button>
      </form>
      {attempt.data && (
        <p role="status" aria-label={`Answer from ${c.label}`}>
          {attempt.data.ok
            ? `${attempt.data.text} (${attempt.data.model}, ${attempt.data.input_tokens + attempt.data.output_tokens} tokens)`
            : `It didn't work: ${attempt.data.text}`}
        </p>
      )}
      <ErrorNote error={check.error ?? update.error ?? remove.error ?? attempt.error} />
    </li>
  )
}
