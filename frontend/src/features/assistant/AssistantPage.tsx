import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'

/** Chat with FORGE's native engine. Conversations are private to you inside the workspace. */
export function AssistantPage() {
  const { workspaceId = '', conversationId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const ws = { workspace_id: workspaceId }

  const conversations = useQuery({
    queryKey: queryKeys.conversations(workspaceId),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/conversations', { params: { path: ws } })),
  })

  const start = useMutation({
    mutationFn: async () =>
      unwrap(await api.POST('/api/v1/w/{workspace_id}/conversations', { params: { path: ws } })),
    onSuccess: async (created) => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.conversations(workspaceId) })
      await navigate(`/w/${workspaceId}/assistant/${created.id}`)
    },
  })

  return (
    <section className="assistant">
      <aside className="conversations" aria-label="Conversations">
        <button type="button" onClick={() => start.mutate()} disabled={start.isPending}>
          New conversation
        </button>
        <ErrorNote error={start.error ?? conversations.error} />
        <ul className="list conversation-list">
          {conversations.data?.map((c) => (
            <li key={c.id} className={c.id === conversationId ? 'selected' : undefined}>
              <Link to={`/w/${workspaceId}/assistant/${c.id}`}>{c.title}</Link>
            </li>
          ))}
        </ul>
      </aside>
      {conversationId ? (
        <Conversation key={conversationId} workspaceId={workspaceId} conversationId={conversationId} />
      ) : (
        <div className="empty-chat">
          <h1>Assistant</h1>
          <p className="muted">
            FORGE answers with its own deterministic engine; no external AI is used unless your
            workspace connects one. Start a conversation and say <q>help</q>.
          </p>
        </div>
      )}
    </section>
  )
}

function Conversation({ workspaceId, conversationId }: { workspaceId: string; conversationId: string }) {
  const queryClient = useQueryClient()
  const [text, setText] = useState('')
  const bottom = useRef<HTMLDivElement>(null)
  const path = { workspace_id: workspaceId, conversation_id: conversationId }
  const key = queryKeys.conversation(workspaceId, conversationId)

  const detail = useQuery({
    queryKey: key,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/conversations/{conversation_id}', {
          params: { path },
        }),
      ),
  })

  const send = useMutation({
    mutationFn: async (message: string) =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/conversations/{conversation_id}/messages', {
          params: { path },
          body: { text: message },
        }),
      ),
    onSuccess: async () => {
      setText('')
      await queryClient.invalidateQueries({ queryKey: key })
      await queryClient.invalidateQueries({ queryKey: queryKeys.conversations(workspaceId) })
      await queryClient.invalidateQueries({ queryKey: queryKeys.preferences(workspaceId) })
    },
  })

  const count = detail.data?.messages.length ?? 0
  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: 'end' })
  }, [count])

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (text.trim()) send.mutate(text.trim())
  }

  if (detail.isPending) return <p className="loading">Loading…</p>
  if (detail.error) return <ErrorNote error={detail.error} />

  return (
    <div className="chat">
      <h1>{detail.data.title}</h1>
      <ol className="messages" aria-live="polite">
        {detail.data.messages.map((m) => (
          <li key={m.id} className={`message ${m.role}`}>
            <span className="visually-hidden">{m.role === 'user' ? 'You' : 'FORGE'}: </span>
            {m.content}
            {m.answered_by && (
              <small className="muted" style={{ display: 'block', marginTop: '0.25rem' }}>
                Answered by {m.answered_by}, an external model connected with your workspace's key.
              </small>
            )}
          </li>
        ))}
        {send.isPending && (
          <li className="message assistant typing" aria-label="FORGE is thinking">
            <i />
            <i />
            <i />
          </li>
        )}
      </ol>
      <div ref={bottom} />
      <ErrorNote error={send.error} />
      <form className="inline-form" onSubmit={submit} aria-label="Send a message">
        <input
          aria-label="Message"
          placeholder="Ask FORGE…"
          value={text}
          maxLength={4000}
          onChange={(e) => setText(e.target.value)}
          autoFocus
        />
        <button type="submit" disabled={send.isPending}>
          Send
        </button>
      </form>
    </div>
  )
}
