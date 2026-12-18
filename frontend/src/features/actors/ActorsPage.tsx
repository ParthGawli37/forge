import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useParams } from 'react-router'
import { api, unwrap, type Schemas } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { useMe } from '../auth/useMe'

type ActorRow = Schemas['ActorRead']
type Kind = Schemas['ActorKind']
type Grant = Schemas['PermissionRead']['decision']

const KIND_LABELS: Record<Kind, string> = {
  llm_client: 'LLM client',
  agent: 'Agent',
  service: 'Service',
}
type Expiry = 30 | 90 | 365 | 0 // 0: never
const EXPIRY_CHOICES: { days: Expiry; label: string }[] = [
  { days: 30, label: '30 days' },
  { days: 90, label: '90 days' },
  { days: 365, label: '1 year' },
  { days: 0, label: 'Never (revoke by hand)' },
]

function when(value: string | null | undefined): string {
  return value ? new Date(value).toLocaleString() : 'never'
}

/**
 * AI actors: LLM clients (Claude, GPT, Gemini), agents (Sentinel) and services that work in this
 * workspace with their own token. What they do is recorded under their name and the Owner's.
 */
export function ActorsPage() {
  const { workspaceId = '' } = useParams()
  const queryClient = useQueryClient()
  const me = useMe()
  const isOwner = me.data?.workspaces.find((w) => w.id === workspaceId)?.role === 'owner'
  const ws = { workspace_id: workspaceId }
  const list = useQuery({
    queryKey: queryKeys.actors(workspaceId),
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/actors', { params: { path: ws } })),
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: queryKeys.actors(workspaceId) })

  const [kind, setKind] = useState<Kind>('llm_client')
  const [name, setName] = useState('')
  const [provider, setProvider] = useState('')
  const [description, setDescription] = useState('')
  const add = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/actors', {
          params: { path: ws },
          body: { kind, name, provider, description },
        }),
      ),
    onSuccess: async () => {
      setName('')
      setProvider('')
      setDescription('')
      await refresh()
    },
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    add.mutate()
  }

  return (
    <section>
      <h1>AI actors</h1>
      <p className="muted">
        LLM clients such as Claude, GPT and Gemini, and agents such as Sentinel, connect to FORGE with their own
        token. Everything they do is recorded under their name and the name of the person responsible. An actor never
        has more than a Member&apos;s rights.
      </p>
      <ErrorNote error={list.error} />

      <h2>Actors</h2>
      {list.data?.length === 0 && <p className="muted">No AI actors yet.</p>}
      <ul className="list" aria-label="Actors">
        {list.data?.map((a) => (
          <ActorItem key={a.id} workspaceId={workspaceId} actor={a} isOwner={isOwner} onChange={refresh} />
        ))}
      </ul>

      {isOwner && (
        <form onSubmit={submit} aria-labelledby="add-actor">
          <h2 id="add-actor">Add an actor</h2>
          <div className="row">
            <label>
              Kind{' '}
              <select value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
                {(Object.keys(KIND_LABELS) as Kind[]).map((k) => (
                  <option key={k} value={k}>
                    {KIND_LABELS[k]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Name <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} required />
            </label>
            <label>
              Provider{' '}
              <input
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
                list="actor-providers"
                maxLength={40}
                placeholder="anthropic"
              />
              <datalist id="actor-providers">
                <option value="anthropic" />
                <option value="openai" />
                <option value="google" />
                <option value="sentinel" />
                <option value="custom" />
              </datalist>
            </label>
          </div>
          <label>
            Description{' '}
            <input value={description} onChange={(e) => setDescription(e.target.value)} maxLength={500} />
          </label>
          <div className="row">
            <button type="submit" disabled={add.isPending || !name.trim()}>
              Add actor
            </button>
          </div>
          <ErrorNote error={add.error} />
        </form>
      )}
    </section>
  )
}

function ActorItem({
  workspaceId,
  actor,
  isOwner,
  onChange,
}: {
  workspaceId: string
  actor: ActorRow
  isOwner: boolean
  onChange: () => Promise<unknown>
}) {
  const path = { workspace_id: workspaceId, actor_id: actor.id }
  const [showTokens, setShowTokens] = useState(false)
  const [showPermissions, setShowPermissions] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [newName, setNewName] = useState<string | null>(null) // null: not renaming
  const rename = useMutation({
    mutationFn: async (name: string) =>
      unwrap(
        await api.PATCH('/api/v1/w/{workspace_id}/actors/{actor_id}', {
          params: { path },
          body: { name },
        }),
      ),
    onSuccess: async () => {
      setNewName(null)
      await onChange()
    },
  })
  const submitRename = (e: FormEvent) => {
    e.preventDefault()
    if (newName?.trim()) rename.mutate(newName.trim())
  }
  const toggle = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.PATCH('/api/v1/w/{workspace_id}/actors/{actor_id}', {
          params: { path },
          body: { disabled: !actor.disabled },
        }),
      ),
    onSuccess: onChange,
  })
  const remove = useMutation({
    mutationFn: async () =>
      unwrap(await api.DELETE('/api/v1/w/{workspace_id}/actors/{actor_id}', { params: { path } })),
    onSuccess: onChange,
  })
  return (
    <li>
      <strong>{actor.name}</strong> · {KIND_LABELS[actor.kind]}
      {actor.provider && <> · {actor.provider}</>}
      {actor.disabled && <> · <span role="status">disabled</span></>}
      <div className="muted">
        {actor.description && <>{actor.description} · </>}
        {actor.active_tokens} active {actor.active_tokens === 1 ? 'token' : 'tokens'} · last used{' '}
        {when(actor.last_used_at)}
      </div>
      {isOwner && newName !== null && (
        <form onSubmit={submitRename} className="row">
          <label>
            New name for {actor.name}{' '}
            <input value={newName} onChange={(e) => setNewName(e.target.value)} maxLength={100} required />
          </label>
          <button type="submit" disabled={rename.isPending || !newName.trim()}>
            Save name
          </button>
          <button type="button" className="secondary" onClick={() => setNewName(null)}>
            Cancel
          </button>
        </form>
      )}
      {isOwner && (
        <div className="row">
          {newName === null && (
            <button type="button" className="secondary" onClick={() => setNewName(actor.name)}>
              Rename
            </button>
          )}
          <button type="button" className="secondary" onClick={() => setShowTokens((v) => !v)} aria-expanded={showTokens}>
            {showTokens ? 'Hide tokens' : 'Tokens'}
          </button>
          <button
            type="button"
            className="secondary"
            onClick={() => setShowPermissions((v) => !v)}
            aria-expanded={showPermissions}
          >
            {showPermissions ? 'Hide permissions' : 'Permissions'}
          </button>
          <button type="button" className="secondary" onClick={() => toggle.mutate()} disabled={toggle.isPending}>
            {actor.disabled ? 'Enable' : 'Disable'}
          </button>
          {confirmDelete ? (
            <button type="button" onClick={() => remove.mutate()} disabled={remove.isPending}>
              Confirm delete {actor.name}
            </button>
          ) : (
            <button type="button" className="secondary" onClick={() => setConfirmDelete(true)}>
              Delete
            </button>
          )}
        </div>
      )}
      <ErrorNote error={toggle.error ?? remove.error ?? rename.error} />
      {isOwner && showTokens && <Tokens workspaceId={workspaceId} actor={actor} onChange={onChange} />}
      {isOwner && showPermissions && <Permissions workspaceId={workspaceId} actor={actor} />}
    </li>
  )
}

function Tokens({
  workspaceId,
  actor,
  onChange,
}: {
  workspaceId: string
  actor: ActorRow
  onChange: () => Promise<unknown>
}) {
  const queryClient = useQueryClient()
  const path = { workspace_id: workspaceId, actor_id: actor.id }
  const key = queryKeys.actorTokens(workspaceId, actor.id)
  const tokens = useQuery({
    queryKey: key,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/actors/{actor_id}/tokens', { params: { path } })),
  })
  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: key })
    await onChange()
  }
  const [name, setName] = useState('')
  const [days, setDays] = useState<Expiry>(90)
  const [secret, setSecret] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const [copyFailed, setCopyFailed] = useState(false)
  const issue = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/actors/{actor_id}/tokens', {
          params: { path },
          body: { name, expires_in_days: days || null },
        }),
      ),
    onSuccess: async (issued) => {
      setSecret(issued.token)
      setCopied(false)
      setCopyFailed(false)
      setName('')
      await refresh()
    },
  })
  const revoke = useMutation({
    mutationFn: async (tokenId: string) =>
      unwrap(
        await api.DELETE('/api/v1/w/{workspace_id}/actors/{actor_id}/tokens/{token_id}', {
          params: { path: { ...path, token_id: tokenId } },
        }),
      ),
    onSuccess: refresh,
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    issue.mutate()
  }
  const copy = async () => {
    if (!secret) return
    try {
      if (!navigator.clipboard) throw new Error('no clipboard')
      await navigator.clipboard.writeText(secret)
      setCopied(true)
      setCopyFailed(false)
    } catch {
      // Keep the secret on screen so it can be selected and copied by hand.
      setCopied(false)
      setCopyFailed(true)
    }
  }

  return (
    <div aria-label={`Tokens for ${actor.name}`} role="group">
      {secret && (
        <div role="alert">
          <p>
            Copy this token now. FORGE keeps only its hash, so it can&apos;t be shown again.
          </p>
          <code>{secret}</code>{' '}
          <button type="button" className="secondary" onClick={copy}>
            {copied ? 'Copied' : 'Copy'}
          </button>{' '}
          <button type="button" className="secondary" onClick={() => setSecret(null)}>
            Done
          </button>
          {copyFailed && (
            <p role="status">Couldn&apos;t copy automatically. Select the token and copy it by hand.</p>
          )}
          <ConnectSteps secret={secret} />
        </div>
      )}
      <ErrorNote error={tokens.error} />
      {tokens.data?.length === 0 && <p className="muted">No tokens yet.</p>}
      <ul className="list">
        {tokens.data?.map((t) => (
          <li key={t.id}>
            <code>{t.prefix}…</code> {t.name} · expires {t.expires_at ? when(t.expires_at) : 'never'} · last used{' '}
            {when(t.last_used_at)}
            {t.revoked ? (
              <> · revoked</>
            ) : (
              <>
                {' '}
                <button
                  type="button"
                  className="secondary"
                  onClick={() => revoke.mutate(t.id)}
                  disabled={revoke.isPending}
                >
                  Revoke {t.name}
                </button>
              </>
            )}
          </li>
        ))}
      </ul>
      <form onSubmit={submit} className="row">
        <label>
          Token name <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} required />
        </label>
        <label>
          Expires{' '}
          <select value={days} onChange={(e) => setDays(Number(e.target.value) as Expiry)}>
            {EXPIRY_CHOICES.map((c) => (
              <option key={c.days} value={c.days}>
                {c.label}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" disabled={issue.isPending || !name.trim()}>
          Create token
        </button>
      </form>
      <ErrorNote error={issue.error ?? revoke.error} />
    </div>
  )
}

const GRANT_LABELS: Record<Grant, string> = { allow: 'Allow', ask: 'Ask me first', deny: 'Deny' }

/** How to plug the token into an AI client: FORGE's MCP server, then the REST API for agents. */
export function ConnectSteps({ secret }: { secret: string }) {
  const url = `${window.location.origin}/api/mcp`
  const desktop = JSON.stringify(
    {
      mcpServers: {
        forge: {
          command: 'npx',
          args: ['-y', 'mcp-remote', url, '--header', 'Authorization:${FORGE_AUTH}'],
          env: { FORGE_AUTH: `Bearer ${secret}` },
        },
      },
    },
    null,
    2,
  )
  const gemini = JSON.stringify(
    { mcpServers: { forge: { httpUrl: url, headers: { Authorization: `Bearer ${secret}` } } } },
    null,
    2,
  )
  return (
    <div aria-label="Connect an AI client" role="group">
      <p>
        Connect it. FORGE&apos;s MCP server is <code>{url}</code>.
      </p>
      <p className="muted">Claude Code (run in a terminal):</p>
      <pre>
        <code>{`claude mcp add --transport http forge ${url} --header "Authorization: Bearer ${secret}"`}</code>
      </pre>
      <p className="muted">
        Claude Desktop (Settings, Developer, Edit config; needs Node.js), then restart Claude Desktop:
      </p>
      <pre>
        <code>{desktop}</code>
      </pre>
      <p className="muted">Gemini CLI (~/.gemini/settings.json):</p>
      <pre>
        <code>{gemini}</code>
      </pre>
      <p className="muted">
        Agents such as Sentinel use the REST API: <code>GET {window.location.origin}/api/ext/v1/capabilities</code>{' '}
        with the header <code>Authorization: Bearer …</code>.
      </p>
    </div>
  )
}

function Permissions({ workspaceId, actor }: { workspaceId: string; actor: ActorRow }) {
  const queryClient = useQueryClient()
  const path = { workspace_id: workspaceId, actor_id: actor.id }
  const key = queryKeys.actorPermissions(workspaceId, actor.id)
  const permissions = useQuery({
    queryKey: key,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/actors/{actor_id}/permissions', { params: { path } })),
  })
  const change = useMutation({
    mutationFn: async ({ capability, grant }: { capability: string; grant: Grant | null }) =>
      unwrap(
        await api.PUT('/api/v1/w/{workspace_id}/actors/{actor_id}/permissions/{capability}', {
          params: { path: { ...path, capability } },
          body: { grant },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: key }),
  })
  return (
    <div aria-label={`Permissions for ${actor.name}`} role="group">
      <p className="muted">
        What {actor.name} may do in FORGE. Reading is allowed by default; changes will always ask you first.
      </p>
      <ErrorNote error={permissions.error ?? change.error} />
      <ul className="list">
        {permissions.data?.map((p) => (
          <li key={p.capability}>
            <label>
              {p.title} <span className="muted">({p.effect === 'read' ? 'reads' : 'changes'} data)</span>{' '}
              <select
                value={p.grant ?? ''}
                disabled={change.isPending}
                onChange={(e) =>
                  change.mutate({ capability: p.capability, grant: (e.target.value || null) as Grant | null })
                }
              >
                <option value="">Default: {GRANT_LABELS[p.default]}</option>
                {(Object.keys(GRANT_LABELS) as Grant[]).map((g) => (
                  <option key={g} value={g}>
                    {GRANT_LABELS[g]}
                  </option>
                ))}
              </select>
            </label>
          </li>
        ))}
      </ul>
    </div>
  )
}
