import { useQuery } from '@tanstack/react-query'
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, useParams } from 'react-router'
import { api, CSRF_HEADER, unwrap } from '../../api/client'
import { useAuthMethods } from '../auth/useAuthMethods'

/**
 * FORGE's home: chat with your own model (BYOK). The model can drive browsers and Android apps
 * on your computer through forge-agent, read documents you attach and hand you Excel files.
 * Chats live in this browser (localStorage); keys stay on the server.
 */

type Json = Record<string, unknown>
type Choice = { id: string; label: string }
type ActionState = 'choose' | 'confirm' | 'running' | 'done' | 'failed' | 'offline' | 'excel'
type Item =
  | { kind: 'user'; text: string; docs?: { name: string; text: string }[] }
  | { kind: 'assistant'; text: string; model?: string | null; error?: string | null }
  | { kind: 'action'; tool: string; args: Json; state: ActionState; choices?: Choice[]; result?: Json }
type Chat = { id: string; title: string; items: Item[] }

const MAX_AUTO_STEPS = 8
const TOOL_LABEL: Record<string, string> = {
  open_website: 'Open website',
  open_app: 'Open Android app',
  look: 'Read the screen',
  run_steps: 'Run steps',
  run_suite: 'Run test suite',
  close: 'Close session',
  make_excel: 'Excel file',
}

const storeKey = (ws: string) => `forge.chats.${ws}`
const newChat = (): Chat => ({ id: crypto.randomUUID(), title: 'New chat', items: [] })

function loadChats(ws: string): Chat[] {
  try {
    const saved = JSON.parse(localStorage.getItem(storeKey(ws)) ?? '[]') as Chat[]
    return saved.length ? saved : [newChat()]
  } catch {
    return [newChat()]
  }
}

/** Screenshots are big: keep them on screen, not in storage. */
function stripShots(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(stripShots)
  if (value && typeof value === 'object') {
    const out: Json = {}
    for (const [k, v] of Object.entries(value as Json)) if (k !== 'screenshot') out[k] = stripShots(v)
    return out
  }
  return value
}

function saveChats(ws: string, chats: Chat[]) {
  try {
    localStorage.setItem(storeKey(ws), JSON.stringify(stripShots(chats.slice(0, 30))))
  } catch {
    /* storage full: the chat still works for this visit */
  }
}

/** What the model sees: the conversation, its own tool calls and their results. */
function toMessages(items: Item[]): { role: 'user' | 'assistant'; content: string }[] {
  const out: { role: 'user' | 'assistant'; content: string }[] = []
  for (const item of items) {
    if (item.kind === 'user') {
      const docs = (item.docs ?? []).map((d) => `[document: ${d.name}]\n${d.text}`).join('\n\n')
      out.push({ role: 'user', content: docs ? `${docs}\n\n${item.text}` : item.text })
    } else if (item.kind === 'assistant') {
      if (item.text) out.push({ role: 'assistant', content: item.text })
    } else {
      const call = '```forge\n' + JSON.stringify({ tool: item.tool, ...item.args }) + '\n```'
      out.push({ role: 'assistant', content: call })
      if (item.state === 'done' || item.state === 'failed') {
        const result = JSON.stringify(stripShots(item.result ?? {})).slice(0, 12000)
        out.push({ role: 'user', content: `[tool result] ${item.state === 'done' ? 'ok' : 'failed'}: ${result}` })
      } else if (item.state === 'excel') {
        out.push({ role: 'user', content: '[tool result] ok: the Excel file was offered to the tester' })
      } else if (item.state === 'offline') {
        out.push({ role: 'user', content: '[tool result] failed: the FORGE agent is not connected' })
      } else {
        out.push({ role: 'user', content: '[tool result] not run: the tester did not approve it' })
      }
    }
  }
  // Providers want the conversation to alternate and start with the user.
  const merged: typeof out = []
  for (const m of out) {
    const last = merged[merged.length - 1]
    if (last && last.role === m.role) last.content += '\n\n' + m.content
    else merged.push({ ...m })
  }
  while (merged[0]?.role === 'assistant') merged.shift()
  return merged
}

async function rawPost(url: string, body: BodyInit, json = true): Promise<Response> {
  const headers: Record<string, string> = { [CSRF_HEADER]: '1' }
  if (json) headers['content-type'] = 'application/json'
  const res = await fetch(url, { method: 'POST', body, headers, credentials: 'same-origin' })
  if (!res.ok) {
    const err = (await res.json().catch(() => ({}))) as { error?: { message?: string } }
    throw new Error(err.error?.message ?? `Request failed (${res.status})`)
  }
  return res
}

/** Errors that explain themselves in the reply text; anything else is a tool problem. */
const QUIET_ERRORS = new Set(['no_model', 'models_off', 'provider', 'agent_offline'])

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

export function ChatPage() {
  const { workspaceId = '' } = useParams()
  const methods = useAuthMethods()
  const ws = { workspace_id: workspaceId }
  const [chats, setChats] = useState<Chat[]>(() => loadChats(workspaceId))
  const [currentId, setCurrentId] = useState(() => chats[0]?.id ?? '')
  const [text, setText] = useState('')
  const [docs, setDocs] = useState<{ name: string; text: string }[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const [showConnect, setShowConnect] = useState(false)
  const bottom = useRef<HTMLDivElement>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const chatsRef = useRef(chats)

  const chat = chats.find((c) => c.id === currentId) ?? chats[0]!

  const agent = useQuery({
    queryKey: ['agent', workspaceId],
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/agent', { params: { path: ws } })),
    refetchInterval: 10_000,
  })
  const token = useQuery({
    queryKey: ['agent-token', workspaceId],
    enabled: showConnect,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/agent/token', { params: { path: ws } })),
  })

  useEffect(() => saveChats(workspaceId, chats), [chats, workspaceId])
  useEffect(() => bottom.current?.scrollIntoView?.({ block: 'end' }), [chat.items.length, busy])

  // Mutations go through the ref first: async steps read it before React re-renders.
  const commit = (next: Chat[]) => {
    chatsRef.current = next
    setChats(next)
  }
  const update = (id: string, fn: (items: Item[]) => Item[]) =>
    commit(chatsRef.current.map((c) => (c.id === id ? { ...c, items: fn(c.items) } : c)))
  const itemsOf = (id: string) => chatsRef.current.find((c) => c.id === id)?.items ?? []

  async function downloadExcel(args: Json) {
    const res = await rawPost(`/api/v1/w/${workspaceId}/chat/excel`, JSON.stringify(args))
    const blob = await res.blob()
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = String(args.filename ?? 'forge.xlsx')
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 10_000)
  }

  /** Ask the model, act on its tool call, feed results back, until it just talks. */
  async function think(chatId: string, steps = 0) {
    setBusy('Thinking…')
    try {
      const reply = unwrap(
        await api.POST('/api/v1/w/{workspace_id}/chat', {
          params: { path: ws },
          body: { messages: toMessages(itemsOf(chatId)).slice(-300) },
        }),
      )
      const add: Item[] = []
      if (reply.text || !reply.tool)
        add.push({ kind: 'assistant', text: reply.text, model: reply.model, error: reply.error })
      if (reply.tool) {
        const args = (reply.args ?? {}) as Json
        const choices = reply.choices ?? []
        let state: ActionState = 'running'
        if (reply.tool === 'make_excel') state = 'excel'
        else if (reply.error === 'agent_offline') state = 'offline'
        else if (choices.length > 1) state = 'choose'
        else if (reply.confirm) state = 'confirm'
        else if (choices.length === 0 && (reply.tool === 'open_website' || reply.tool === 'open_app') && !args.target)
          state = 'offline'
        add.push({ kind: 'action', tool: reply.tool, args, state, choices })
      }
      update(chatId, (items) => [...items, ...add])
      const action = add.find((i) => i.kind === 'action')
      if (action?.kind === 'action') {
        if (action.state === 'excel') await downloadExcel(action.args).catch((e: Error) => setProblem(e.message))
        if (action.state === 'running') await runAction(chatId, itemsOf(chatId).length - 1, steps + 1)
      }
    } catch (e) {
      setProblem((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  async function runAction(chatId: string, index: number, steps: number) {
    const item = itemsOf(chatId)[index]
    if (item?.kind !== 'action') return
    const set = (patch: Partial<Extract<Item, { kind: 'action' }>>) =>
      update(chatId, (items) => items.map((it, i) => (i === index && it.kind === 'action' ? { ...it, ...patch } : it)))
    set({ state: 'running' })
    setBusy(`${TOOL_LABEL[item.tool] ?? item.tool} on your computer…`)
    let result: Json = {}
    let ok = false
    try {
      const job = unwrap(
        await api.POST('/api/v1/w/{workspace_id}/agent/jobs', {
          params: { path: ws },
          body: { tool: item.tool, args: item.args },
        }),
      )
      let misses = 0
      for (;;) {
        await sleep(1000)
        let now
        try {
          now = unwrap(
            await api.GET('/api/v1/w/{workspace_id}/agent/jobs/{job_id}', {
              params: { path: { ...ws, job_id: job.id } },
            }),
          )
          misses = 0
        } catch (e) {
          if (++misses > 30) throw e // a blip in polling is not a failed job
          continue
        }
        if (now.status === 'done' || now.status === 'failed') {
          ok = now.status === 'done'
          result = (now.result ?? {}) as Json
          break
        }
      }
    } catch (e) {
      result = { error: (e as Error).message }
    }
    set({ state: ok ? 'done' : 'failed', result })
    if (steps >= MAX_AUTO_STEPS) {
      update(chatId, (items) => [
        ...items,
        { kind: 'assistant', text: `I've taken ${steps} steps in a row. Say "continue" to let me carry on.` },
      ])
      setBusy(null)
      return
    }
    await think(chatId, steps)
  }

  async function onSend(e?: FormEvent) {
    e?.preventDefault()
    const message = text.trim()
    if ((!message && !docs.length) || busy) return
    setProblem(null)
    const chatId = chat.id
    const user: Item = { kind: 'user', text: message || 'Read the attached document(s).', docs }
    commit(
      chatsRef.current.map((c) =>
        c.id === chatId
          ? { ...c, title: c.items.length ? c.title : (message || docs[0]?.name || 'Chat').slice(0, 60), items: [...c.items, user] }
          : c,
      ),
    )
    setText('')
    setDocs([])
    await think(chatId)
  }

  function onKey(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      void onSend()
    }
  }

  async function onFiles(files: FileList | null) {
    if (!files) return
    setProblem(null)
    for (const file of Array.from(files)) {
      setBusy(`Reading ${file.name}…`)
      try {
        const form = new FormData()
        form.append('file', file)
        const res = await rawPost(`/api/v1/w/${workspaceId}/chat/extract`, form, false)
        const doc = (await res.json()) as { name: string; text: string; truncated: boolean }
        setDocs((d) => [...d, { name: doc.name + (doc.truncated ? ' (first part)' : ''), text: doc.text }])
      } catch (e) {
        setProblem(`${file.name}: ${(e as Error).message}`)
      }
    }
    setBusy(null)
    if (fileInput.current) fileInput.current.value = ''
  }

  const pick = (index: number, target: string) => {
    const item = chat.items[index]
    const needsConfirm = item?.kind === 'action' && Boolean(item.args.apk)
    update(chat.id, (items) =>
      items.map((it, i) =>
        i === index && it.kind === 'action'
          ? { ...it, args: { ...it.args, target }, state: needsConfirm ? 'confirm' : it.state }
          : it,
      ),
    )
    if (needsConfirm) return
    void runAction(chat.id, index, 1).finally(() => setBusy(null))
  }

  const decline = (index: number) =>
    update(chat.id, (items) =>
      items.map((it, i) => (i === index && it.kind === 'action' ? { ...it, state: 'failed', result: { error: 'The tester declined.' } } : it)),
    )

  const inv = (agent.data?.inventory ?? {}) as {
    browsers?: Choice[]
    devices?: (Choice & { ready?: boolean })[]
    session?: { target?: string; location?: string } | null
  }

  return (
    <section className="qa-chat">
      <aside className="qa-chat-list" aria-label="Chats">
        <button
          type="button"
          onClick={() => {
            const c = newChat()
            commit([c, ...chatsRef.current])
            setCurrentId(c.id)
          }}
        >
          New chat
        </button>
        <ul className="list">
          {chats.map((c) => (
            <li key={c.id} className={c.id === chat.id ? 'selected' : undefined}>
              <button type="button" className="link-button" onClick={() => setCurrentId(c.id)}>
                {c.title}
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <div className="qa-chat-main">
        <div className="agent-bar" role="status">
          {agent.data?.connected ? (
            <span>
              <span className="dot on" aria-hidden="true" /> PC connected ·{' '}
              {(inv.browsers ?? []).map((b) => b.label).join(', ') || 'no browsers'}
              {inv.devices?.length ? ` · ${inv.devices.map((d) => d.label).join(', ')}` : ''}
              {inv.session ? ` · open: ${inv.session.target} ${inv.session.location ?? ''}` : ''}
            </span>
          ) : (
            <span>
              <span className="dot" aria-hidden="true" /> Your PC isn't connected: chat works, but I can't open
              sites or apps.
            </span>
          )}
          <button type="button" className="secondary" onClick={() => setShowConnect((v) => !v)}>
            {agent.data?.connected ? 'Connection' : 'Connect your PC'}
          </button>
          {methods.data?.models && (
            <Link to={`/w/${workspaceId}/models`} className="secondary button-link">
              Models
            </Link>
          )}
        </div>
        {showConnect && (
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
              <p className="muted">{token.error ? (token.error as Error).message : 'Loading…'}</p>
            )}
            <p className="muted">
              First time: <code>uv tool install --editable backend/packages/forge-agent</code> from your FORGE folder.
              For Android, turn on ADB in BlueStacks (Settings › Advanced) or start an emulator.
            </p>
          </div>
        )}

        <div className="qa-chat-log" aria-live="polite">
          {chat.items.length === 0 && (
            <div className="empty-chat">
              <h1>What should we test?</h1>
              <p className="muted">
                Try: <q>Open saucedemo.com and test the login</q>, <q>Open the app com.android.settings</q>, attach a
                requirements document and say <q>write test cases in Excel</q>.
              </p>
            </div>
          )}
          {chat.items.map((item, i) => (
            <ChatItem
              key={i}
              item={item}
              onPick={(t) => pick(i, t)}
              onConfirm={() => void runAction(chat.id, i, 1).finally(() => setBusy(null))}
              onDecline={() => decline(i)}
              onDownload={() => void downloadExcel(item.kind === 'action' ? item.args : {}).catch((e: Error) => setProblem(e.message))}
              disabled={busy !== null}
            />
          ))}
          {busy && <p className="muted thinking">{busy}</p>}
          {problem && <p className="error" role="alert">{problem}</p>}
          <div ref={bottom} />
        </div>

        <form className="qa-composer" onSubmit={(e) => void onSend(e)}>
          {docs.length > 0 && (
            <div className="doc-chips">
              {docs.map((d, i) => (
                <span key={i} className="chip">
                  {d.name}
                  <button type="button" aria-label={`Remove ${d.name}`} onClick={() => setDocs((all) => all.filter((_, j) => j !== i))}>
                    ×
                  </button>
                </span>
              ))}
            </div>
          )}
          <div className="composer-row">
            <button type="button" className="secondary" onClick={() => fileInput.current?.click()} disabled={busy !== null} aria-label="Attach documents">
              Attach
            </button>
            <input
              ref={fileInput}
              type="file"
              multiple
              hidden
              accept=".txt,.md,.csv,.json,.xml,.feature,.xlsx,.xlsm,.docx,.pdf,.java,.py,.js,.ts,.robot,.html"
              onChange={(e) => void onFiles(e.target.files)}
            />
            <textarea
              aria-label="Message"
              rows={2}
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={onKey}
              placeholder="Ask anything, or tell me what to open and test…"
            />
            <button type="submit" disabled={busy !== null || (!text.trim() && !docs.length)}>
              Send
            </button>
          </div>
        </form>
      </div>
    </section>
  )
}

function ChatItem({
  item,
  onPick,
  onConfirm,
  onDecline,
  onDownload,
  disabled,
}: {
  item: Item
  onPick: (target: string) => void
  onConfirm: () => void
  onDecline: () => void
  onDownload: () => void
  disabled: boolean
}) {
  if (item.kind === 'user')
    return (
      <div className="bubble user">
        {item.docs?.map((d) => (
          <span key={d.name} className="chip">
            {d.name}
          </span>
        ))}
        <p>{item.text}</p>
      </div>
    )
  if (item.kind === 'assistant')
    return (
      <div className={item.error && item.error !== 'agent_offline' ? 'bubble assistant warn' : 'bubble assistant'}>
        <p>{item.text}</p>
        {item.error === 'no_model' && <Link to="models">Connect a model</Link>}
        {item.error === 'models_off' && <Link to="actors">Open AI actors</Link>}
        {item.error && !QUIET_ERRORS.has(item.error) && (
          <small className="muted">Tool call problem: {item.error}</small>
        )}
      </div>
    )
  const label = TOOL_LABEL[item.tool] ?? item.tool
  const summary = describe(item.tool, item.args)
  return (
    <div className={`tool-card state-${item.state}`}>
      <strong>{label}</strong> <span className="muted">{summary}</span>
      {item.state === 'choose' && (
        <div className="choices">
          <p>Which one should I use?</p>
          {item.choices?.map((c) => (
            <button key={c.id} type="button" onClick={() => onPick(c.id)} disabled={disabled}>
              {c.label}
            </button>
          ))}
          <button type="button" className="secondary" onClick={onDecline} disabled={disabled}>
            Cancel
          </button>
        </div>
      )}
      {item.state === 'confirm' && (
        <div className="choices">
          <p>This runs on your computer. Go ahead?</p>
          <button type="button" onClick={onConfirm} disabled={disabled}>
            Run it
          </button>
          <button type="button" className="secondary" onClick={onDecline} disabled={disabled}>
            Cancel
          </button>
        </div>
      )}
      {item.state === 'offline' && (
        <p className="muted">Your PC isn't connected (or has no browser or device for this). Use “Connect your PC” above.</p>
      )}
      {item.state === 'running' && <p className="muted">Running…</p>}
      {item.state === 'excel' && (
        <button type="button" onClick={onDownload}>
          Download {String(item.args.filename ?? 'forge.xlsx')}
        </button>
      )}
      {(item.state === 'done' || item.state === 'failed') && <ToolResult result={item.result ?? {}} failed={item.state === 'failed'} />}
    </div>
  )
}

function describe(tool: string, args: Json): string {
  if (tool === 'open_website') return `${String(args.url)}${args.target ? ` in ${String(args.target)}` : ''}`
  if (tool === 'open_app') return [args.app, args.apk, args.target].filter(Boolean).join(' · ')
  if (tool === 'run_steps') return `${(args.steps as string[] | undefined)?.length ?? 0} step(s)`
  if (tool === 'run_suite') return `${String(args.runner)} in ${String(args.dir)}`
  return ''
}

function ToolResult({ result, failed }: { result: Json; failed: boolean }) {
  const view = (result.now as Json | undefined) ?? result
  const steps = result.steps as { step: string; status: string; error?: string; found_by?: string }[] | undefined
  return (
    <div className="tool-result">
      {failed && <p className="error">{String(result.error ?? 'Failed')}</p>}
      {typeof result.status === 'string' && (
        <p>
          <b>{result.status.toUpperCase()}</b>
        </p>
      )}
      {steps && (
        <ol className="step-list">
          {steps.map((s, i) => (
            <li key={i} className={`step-${s.status}`}>
              {s.status === 'passed' ? '✔' : s.status === 'failed' ? '✘' : '–'} {s.step}
              {s.error && <small> — {s.error}</small>}
            </li>
          ))}
        </ol>
      )}
      {typeof result.exit_code === 'number' && (
        <p>
          Exit code {result.exit_code} · {JSON.stringify(result.totals)}
          {result.zip ? ` · results: ${String(result.zip)}` : ''}
        </p>
      )}
      {typeof view.location === 'string' && (
        <p className="muted">
          {typeof view.title === 'string' && view.title ? `${view.title} · ` : ''}
          {view.location}
        </p>
      )}
      {typeof view.screenshot === 'string' && <img className="shot" src={view.screenshot} alt="What the agent sees" />}
      {(Array.isArray(view.elements) || typeof result.output_tail === 'string') && (
        <details>
          <summary>Details</summary>
          {Array.isArray(view.elements) && <pre>{(view.elements as string[]).join('\n')}</pre>}
          {typeof result.output_tail === 'string' && <pre>{result.output_tail}</pre>}
        </details>
      )}
    </div>
  )
}
