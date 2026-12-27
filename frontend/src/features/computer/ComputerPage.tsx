import { useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router'
import { api, unwrap } from '../../api/client'

type Item = { id: string; label: string }

/** Pairs FORGE with forge-agent, the helper that works on the user's own computer. */
export function ComputerPage() {
  const { workspaceId = '' } = useParams()
  const path = { workspace_id: workspaceId }
  const agent = useQuery({
    queryKey: ['agent', workspaceId],
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/agent', { params: { path } })),
    refetchInterval: 10_000,
  })
  const token = useQuery({
    queryKey: ['agent-token', workspaceId],
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/agent/token', { params: { path } })),
  })
  const inventory = (agent.data?.inventory ?? {}) as { browsers?: Item[]; devices?: Item[] }
  const found = [...(inventory.browsers ?? []), ...(inventory.devices ?? [])].map((i) => i.label)

  return (
    <section>
      <h1>Your PC</h1>
      <p className="muted">
        FORGE works on your computer through a small helper that you start yourself. It stops when you close it.
      </p>
      <div className="agent-bar" role="status">
        {agent.isError ? (
          <span>Could not check the connection.</span>
        ) : agent.data?.connected ? (
          <span>
            <span className="dot on" aria-hidden="true" /> Connected
            {found.length > 0 && ` · found ${found.join(', ')}`}
          </span>
        ) : (
          <span>
            <span className="dot" aria-hidden="true" /> {agent.isPending ? 'Checking…' : 'Not connected'}
          </span>
        )}
      </div>
      <h2>Connect</h2>
      <div className="connect-box">
        <p>Run this in a terminal on your PC and leave it open:</p>
        {token.data ? (
          <>
            <pre>{token.data.command}</pre>
            <button type="button" onClick={() => void navigator.clipboard?.writeText(token.data.command)}>
              Copy
            </button>
          </>
        ) : (
          <p className="muted">{token.error ? token.error.message : 'Loading…'}</p>
        )}
        <p className="muted">
          First time: <code>uv tool install --editable backend/packages/forge-agent</code> from your FORGE folder.
        </p>
      </div>
    </section>
  )
}
