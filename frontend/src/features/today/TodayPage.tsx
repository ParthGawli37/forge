import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useParams } from 'react-router'
import { api, unwrap, type Schemas } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { useMe } from '../auth/useMe'
import { greeting } from '../dashboard/greeting'
import { ChatExports } from './ChatExports'
import { ClickUpPanel } from './ClickUpPanel'
import { AlertsPanel } from './AlertsPanel'
import { PhonePanel } from './PhonePanel'
import { PERIODS, periodRange, type PeriodId } from './period'
import { reminderDue } from './reminder'
import { groupByTopic, summarise, type Item, type Topic } from './topics'

type Line = Schemas['LineRead']
type Source = Schemas['SourceRead']
type GitHubState = Schemas['TodayRead']['github']

const KIND: Record<string, string> = { pull: 'PR', issue: 'Issue', commit: 'Commit', review: 'Review', comment: 'Comment' }

const clock = (iso: string, withDay: boolean) =>
  new Date(iso).toLocaleString(undefined, {
    hour: 'numeric',
    minute: '2-digit',
    ...(withDay ? { day: 'numeric', month: 'short' } : {}),
  })

/** Home: what needs you, what happened in the places FORGE watches, and your checklist. */
export function TodayPage() {
  const { workspaceId = '' } = useParams()
  const me = useMe()
  const owner = me.data?.workspaces.find((w) => w.id === workspaceId)?.role === 'owner'
  return (
    <section className="today">
      {owner ? (
        <OwnerToday workspaceId={workspaceId} name={me.data?.display_name ?? ''} />
      ) : (
        <>
          <h1>
            {greeting()}, {me.data?.display_name}
          </h1>
          <p>The Today page belongs to the workspace owner. Your projects are under Projects.</p>
        </>
      )}
    </section>
  )
}

function OwnerToday({ workspaceId, name }: { workspaceId: string; name: string }) {
  const path = { workspace_id: workspaceId }
  const queryClient = useQueryClient()
  const [period, setPeriod] = useState<PeriodId>('today')
  const page = useQuery({
    queryKey: queryKeys.today(workspaceId, period),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/monitor', { params: { path, query: periodRange(period) } })),
    refetchInterval: 30_000,
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: queryKeys.todayAll(workspaceId) })

  const add = useMutation({
    mutationFn: async (body: Schemas['LineCreate']) =>
      unwrap(await api.POST('/api/v1/w/{workspace_id}/monitor/checklist', { params: { path }, body })),
    onSuccess: refresh,
  })
  const tick = useMutation({
    mutationFn: async ({ id, done }: { id: string; done: boolean }) =>
      unwrap(
        await api.PATCH('/api/v1/w/{workspace_id}/monitor/checklist/{line_id}', {
          params: { path: { ...path, line_id: id } },
          body: { done },
        }),
      ),
    onSettled: refresh,
  })
  const dismiss = useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/monitor/items/{item_id}/dismiss', {
          params: { path: { ...path, item_id: id } },
        }),
      ),
    onSettled: refresh,
  })
  const remove = useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.DELETE('/api/v1/w/{workspace_id}/monitor/checklist/{line_id}', {
          params: { path: { ...path, line_id: id } },
        }),
      ),
    onSettled: refresh,
  })

  const data = page.data
  const open = data?.checklist.filter((l) => !l.done_at) ?? []
  const done = data?.checklist.filter((l) => l.done_at) ?? []
  const listed = new Set(data?.checklist.flatMap((l) => (l.item ? [l.item.id] : [])))
  const [query, setQuery] = useState('')
  const names = new Map(data?.sources.map((s) => [s.id, s.name]))
  const addItem = (item: Item) => add.mutate({ title: lineTitle(item), item_id: item.id })
  const itemActions = { workspaceId, names, listed, busy: add.isPending, onAdd: addItem }
  const topics = data ? groupByTopic(data.items, data.sources) : []
  const lineActions = {
    now: page.dataUpdatedAt,
    names,
    workspaceId,
    onTick: (id: string, isDone: boolean) => tick.mutate({ id, done: isDone }),
    onRemove: (id: string) => remove.mutate(id),
    busy: tick.isPending || remove.isPending,
  }

  return (
    <>
      <header className="hero">
        <div>
          <p className="eyebrow">Today</p>
          <h1>
            {greeting()}, {name}
          </h1>
          <p>{data ? headline(open.length, data.sources) : 'Loading…'}</p>
        </div>
        <label>
          Show{' '}
          <select value={period} onChange={(e) => setPeriod(e.target.value as PeriodId)}>
            {PERIODS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
      </header>
      {page.error && <ErrorNote error={page.error} />}
      {data && reminderDue(data.inbox, page.dataUpdatedAt) && (
        <p role="status" className="panel">
          <strong>Time for today’s chat exports.</strong> Export your work chats in WhatsApp and put them in{' '}
          <code>Downloads\Forge\Inbox</code>.
        </p>
      )}
      {data && (
        <div className="today-grid">
          <div>
            <section className="panel" aria-labelledby="needs-you">
              <h2 id="needs-you">Needs you</h2>
              {open.length === 0 && <p className="empty">Nothing is waiting for you.</p>}
              <ul className="list checklist">
                {open.map((line) => (
                  <ChecklistLine key={line.id} line={line} {...lineActions} />
                ))}
              </ul>
              <AddLine onAdd={(body) => add.mutateAsync(body)} busy={add.isPending} />
              {(add.error ?? tick.error ?? remove.error ?? dismiss.error) && (
                <ErrorNote error={(add.error ?? tick.error ?? remove.error ?? dismiss.error)!} />
              )}
              {done.length > 0 && (
                <details>
                  <summary>Done ({done.length})</summary>
                  <ul className="list checklist">
                    {done.map((line) => (
                      <ChecklistLine key={line.id} line={line} {...lineActions} />
                    ))}
                  </ul>
                </details>
              )}
            </section>

            {data.unsure.length > 0 && (
              <section className="panel" aria-labelledby="unsure">
                <h2 id="unsure">Check these</h2>
                <p className="muted">
                  FORGE isn’t sure these need you. Give the same answer 3 times for one person and reason, and FORGE follows
                  it from then on.
                </p>
                <ul className="list">
                  {data.unsure.map((item) => (
                    <li key={item.id}>
                      <p>
                        <strong>{item.reason}</strong> · {item.author} · {names.get(item.source_id)} ·{' '}
                        {clock(item.occurred_at, true)}
                      </p>
                      <Quote text={item.body || item.title} />
                      <p>
                        <button
                          type="button"
                          className="quiet"
                          disabled={add.isPending}
                          onClick={() => addItem(item)}
                          aria-label={`Add ${item.title} to checklist`}
                        >
                          Add to checklist
                        </button>{' '}
                        <button
                          type="button"
                          className="quiet"
                          disabled={dismiss.isPending}
                          onClick={() => dismiss.mutate(item.id)}
                          aria-label={`Not for me: ${item.title}`}
                        >
                          Not for me
                        </button>
                      </p>
                    </li>
                  ))}
                </ul>
                {data.total_unsure > data.unsure.length && (
                  <p className="muted">
                    Showing the newest {data.unsure.length} of {data.total_unsure}.
                  </p>
                )}
              </section>
            )}

            <section className="panel" aria-labelledby="happened">
              <h2 id="happened">What happened</h2>
              <SearchBox query={query} onSearch={setQuery} />
              {query ? (
                <Found query={query} sources={data.sources} {...itemActions} />
              ) : (
                <>
                  {data.items.length > 0 ? (
                    <p className="muted">{summarise(data.items)}</p>
                  ) : (
                    <NothingYet sources={data.sources} />
                  )}
                  {data.total_items > data.items.length && (
                    <p className="muted">
                      Showing the newest {data.items.length} of {data.total_items}. Choose a shorter period or search to see
                      the rest.
                    </p>
                  )}
                  {topics.map((topic) => (
                    <TopicCard key={topic.key} topic={topic} withDay={period === 'week'} {...itemActions} />
                  ))}
                </>
              )}
            </section>
          </div>
          <div>
            <ClickUpPanel
              workspaceId={workspaceId}
              state={data.clickup}
              list={data.task_list}
              openLines={open.length}
              onChange={refresh}
            />
            {data.phone !== 'needs_local_mode' && (
              <AlertsPanel
                workspaceId={workspaceId}
                alerts={data.alerts}
                me={data.inbox?.me ?? data.sources.find((s) => s.me)?.me ?? ''}
                onChange={refresh}
              />
            )}
            <PhonePanel
              workspaceId={workspaceId}
              state={data.phone}
              phones={data.phones}
              me={data.inbox?.me ?? data.sources.find((s) => s.me)?.me ?? ''}
              onChange={refresh}
            />
            <Watching workspaceId={workspaceId} github={data.github} chats={data.chats} inbox={data.inbox} sources={data.sources} onChange={refresh} />
          </div>
        </div>
      )}
    </>
  )
}

function headline(open: number, sources: Source[]) {
  if (sources.length === 0) return 'Add a GitHub repo or a WhatsApp chat, and your own checklist.'
  if (open === 0) return 'Nothing is waiting for you.'
  return open === 1 ? '1 thing needs you.' : `${open} things need you.`
}

const lineTitle = (item: Item) => `${item.topic ? `${item.topic} ` : ''}${item.title}`.slice(0, 300)

function NothingYet({ sources }: { sources: Source[] }) {
  if (sources.length === 0) return <p className="empty">Activity appears here once FORGE watches a repo or has a chat.</p>
  if (sources.some((s) => s.status === 'error' || s.status === 'waiting'))
    return <p className="empty">Nothing to show yet. FORGE has not been able to check everything: see Watching.</p>
  return <p className="empty">No activity in this period.</p>
}

function ChecklistLine({
  line,
  now,
  names,
  workspaceId,
  onTick,
  onRemove,
  busy,
}: {
  line: Line
  now: number
  names: Map<string, string>
  workspaceId: string
  onTick: (id: string, done: boolean) => void
  onRemove: (id: string) => void
  busy: boolean
}) {
  const overdue = !line.done_at && line.due_at !== null && Date.parse(line.due_at) < now
  const facts = [line.item?.reason, line.item?.author && `from ${line.item.author}`, line.item?.kind === 'message' && names.get(line.item.source_id)].filter(Boolean).join(' · ')
  return (
    <li className={line.done_at ? 'done' : undefined}>
      <label className="choice">
        <input
          type="checkbox"
          checked={line.done_at !== null}
          disabled={busy}
          onChange={(e) => onTick(line.id, e.target.checked)}
        />
        <span>{line.title}</span>
      </label>
      <p className="muted">
        {line.due_at && (
          <span className={overdue ? 'error' : undefined}>
            {overdue ? 'Overdue: ' : 'Due '}
            {clock(line.due_at, true)}{' '}
          </span>
        )}
        {facts}{' '}
        {line.item?.url && (
          <a href={line.item.url} target="_blank" rel="noreferrer">
            Open on GitHub
          </a>
        )}{' '}
        {line.task_url && (
          <a href={line.task_url} target="_blank" rel="noreferrer" aria-label={`Open ${line.title} in ClickUp`}>
            Open in ClickUp
          </a>
        )}{' '}
        <button type="button" className="quiet" disabled={busy} onClick={() => onRemove(line.id)} aria-label={`Remove ${line.title}`}>
          Remove
        </button>
      </p>
      {line.item?.kind === 'message' && (line.item.body || line.item.title !== line.title) && (
        <Quote text={line.item.body || line.item.title} />
      )}
      {line.item?.file && <FileLink workspaceId={workspaceId} file={line.item.file} />}
    </li>
  )
}

function AddLine({ onAdd, busy }: { onAdd: (body: Schemas['LineCreate']) => Promise<unknown>; busy: boolean }) {
  const [title, setTitle] = useState('')
  const [due, setDue] = useState('')
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    try {
      await onAdd({ title, due_at: due ? new Date(due).toISOString() : null })
      setTitle('')
      setDue('')
    } catch {
      /* shown by the parent; keep what was typed */
    }
  }
  return (
    <form className="inline-form" onSubmit={(e) => void submit(e)}>
      <label>
        Add to checklist
        <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} required />
      </label>
      <label>
        Due (optional)
        <input type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} />
      </label>
      <button type="submit" disabled={busy || !title.trim()}>
        Add
      </button>
    </form>
  )
}

type ItemActions = {
  workspaceId: string
  names: Map<string, string>
  listed: Set<string>
  busy: boolean
  onAdd: (item: Item) => void
}

function TopicCard({ topic, withDay, ...actions }: { topic: Topic; withDay: boolean } & ItemActions) {
  const isChat = topic.items[0]?.kind === 'message' && !topic.topic
  const heading = topic.topic ? `${topic.topic} ${topic.title}` : isChat ? topic.source : 'Other activity'
  return (
    <article className="topic">
      <h3>
        {heading} {!isChat && <span className="muted">{topic.source}</span>}
      </h3>
      <ul className="list">
        {topic.items.map((item) => (
          <ItemRow key={item.id} item={item} topic={topic} withDay={withDay} {...actions} />
        ))}
      </ul>
    </article>
  )
}

function ItemRow({
  item,
  topic,
  withDay,
  workspaceId,
  names,
  listed,
  busy,
  onAdd,
}: { item: Item; topic: Topic; withDay: boolean } & ItemActions) {
  const isMessage = item.kind === 'message'
  const place = names.get(item.source_id)
  const what = item.kind === 'comment' ? 'Commented' : `${KIND[item.kind] ?? item.kind} ${item.action}`
  const showTitle = !isMessage && item.title !== topic.title && item.kind !== 'comment'
  const text = isMessage ? item.body || item.title : item.body
  return (
    <li>
      <p>
        <time dateTime={item.occurred_at} className="muted">
          {clock(item.occurred_at, withDay)}
        </time>{' '}
        <strong>{isMessage ? item.author : what}</strong>
        {!isMessage && item.author && ` · ${item.author}`}
        {isMessage && place !== topic.source && ` · ${place}`}
        {showTitle && <>: {item.title}</>}
      </p>
      {text && text !== item.file?.name && <Quote text={text} />}
      {item.file && <FileLink workspaceId={workspaceId} file={item.file} />}
      <p className="muted">
        {item.url && (
          <a href={item.url} target="_blank" rel="noreferrer" aria-label={`Open ${item.title} on GitHub`}>
            Open on GitHub
          </a>
        )}{' '}
        {listed.has(item.id) ? (
          'On your checklist'
        ) : (
          <button
            type="button"
            className="quiet"
            disabled={busy}
            onClick={() => onAdd(item)}
            aria-label={`Add ${item.title} to checklist`}
          >
            Add to checklist
          </button>
        )}
      </p>
    </li>
  )
}

function FileLink({ workspaceId, file }: { workspaceId: string; file: NonNullable<Item['file']> }) {
  return (
    <p className="file">
      <a href={`/api/v1/w/${workspaceId}/monitor/files/${file.id}`} download={file.name}>
        {file.name}
      </a>{' '}
      <span className="muted">Saved in your Forge folder: {file.path}</span>
    </p>
  )
}

function SearchBox({ query, onSearch }: { query: string; onSearch: (query: string) => void }) {
  const [text, setText] = useState('')
  return (
    <form
      className="inline-form"
      role="search"
      onSubmit={(e) => {
        e.preventDefault()
        onSearch(text.trim())
      }}
    >
      <label>
        Search kept messages, files and GitHub
        <input type="search" value={text} onChange={(e) => setText(e.target.value)} maxLength={200} />
      </label>
      <button type="submit">Search</button>
      {query && (
        <button
          type="button"
          className="secondary"
          onClick={() => {
            setText('')
            onSearch('')
          }}
        >
          Clear
        </button>
      )}
    </form>
  )
}

function Found({ query, sources, ...actions }: { query: string; sources: Source[] } & ItemActions) {
  const { workspaceId } = actions
  const found = useQuery({
    queryKey: [...queryKeys.todayAll(workspaceId), 'search', query],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/monitor/search', {
          params: { path: { workspace_id: workspaceId }, query: { q: query } },
        }),
      ),
  })
  if (found.error) return <ErrorNote error={found.error} />
  if (!found.data) return <p>Searching…</p>
  return (
    <>
      <p className="muted" role="status">
        {found.data.length === 0
          ? `Nothing found for “${query}”.`
          : `${found.data.length === 200 ? 'The newest 200' : found.data.length} found for “${query}”, from any day.`}
      </p>
      {groupByTopic(found.data, sources).map((topic) => (
        <TopicCard key={topic.key} topic={topic} withDay {...actions} />
      ))}
    </>
  )
}

/** The original words, never a summary. Long ones open on request. */
function Quote({ text }: { text: string }) {
  if (text.length <= 280) return <blockquote>{text}</blockquote>
  return (
    <details>
      <summary>{text.slice(0, 140).trimEnd()}…</summary>
      <blockquote>{text}</blockquote>
    </details>
  )
}

function Watching({
  workspaceId,
  github,
  chats,
  inbox,
  sources,
  onChange,
}: {
  workspaceId: string
  github: GitHubState
  inbox: Schemas['InboxRead'] | null
  chats: Schemas['TodayRead']['chats']
  sources: Source[]
  onChange: () => Promise<void>
}) {
  const path = { workspace_id: workspaceId }
  const [repo, setRepo] = useState('')
  const watch = useMutation({
    mutationFn: async () =>
      unwrap(await api.POST('/api/v1/w/{workspace_id}/monitor/sources', { params: { path }, body: { repo } })),
    onSuccess: async () => {
      setRepo('')
      await onChange()
    },
  })
  const check = useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/monitor/sources/{source_id}/check', {
          params: { path: { ...path, source_id: id } },
        }),
      ),
    onSuccess: onChange,
  })
  const stop = useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.DELETE('/api/v1/w/{workspace_id}/monitor/sources/{source_id}', {
          params: { path: { ...path, source_id: id } },
        }),
      ),
    onSuccess: onChange,
  })
  const [stopping, setStopping] = useState<string | null>(null)
  const error = watch.error ?? check.error ?? stop.error
  return (
    <section className="panel" aria-labelledby="watching">
      <h2 id="watching">Watching</h2>
      <ul className="list" aria-label="Watched repos and chats">
        {sources.map((s) => (
          <li key={s.id}>
            <strong>{s.name}</strong>
            {s.kind === 'whatsapp' ? (
              <p className="muted">
                WhatsApp chat. {s.checked_until && `Imported up to ${clock(s.checked_until, true)}.`}
                {s.last_error && ` ${s.last_error}`}
              </p>
            ) : (
              <SourceStatus source={s} ready={github === 'ready'} />
            )}
            {stopping === s.id ? (
              <div role="group" aria-label={`Remove ${s.name}?`}>
                <p>
                  This also deletes its activity here and the checklist lines made from it
                  {s.kind === 'whatsapp'
                    ? ', and the files FORGE saved from it in your Forge folder. WhatsApp is not changed.'
                    : '. GitHub is not changed.'}
                </p>
                <button type="button" className="danger" disabled={stop.isPending} onClick={() => stop.mutate(s.id)}>
                  Stop and delete
                </button>{' '}
                <button type="button" className="secondary" onClick={() => setStopping(null)}>
                  Keep
                </button>
              </div>
            ) : (
              <p>
                {s.kind === 'github' && (
                  <button
                    type="button"
                    className="quiet"
                    disabled={github !== 'ready' || check.isPending}
                    onClick={() => check.mutate(s.id)}
                  >
                    Check now
                  </button>
                )}{' '}
                <button type="button" className="quiet" onClick={() => setStopping(s.id)}>
                  {s.kind === 'whatsapp' ? 'Delete chat' : 'Stop watching'}
                </button>
              </p>
            )}
          </li>
        ))}
      </ul>
      <form
        className="inline-form"
        onSubmit={(e) => {
          e.preventDefault()
          watch.mutate()
        }}
      >
        <label>
          GitHub repo link
          <input
            value={repo}
            onChange={(e) => setRepo(e.target.value)}
            placeholder="https://github.com/owner/name"
            maxLength={300}
            required
          />
        </label>
        <button type="submit" disabled={watch.isPending || !repo.trim()}>
          Watch
        </button>
      </form>
      {error && <ErrorNote error={error} />}
      <Setup github={github} />
      <p className="muted">FORGE only reads from GitHub, about every 5 minutes. It never changes anything there.</p>
      <ChatExports workspaceId={workspaceId} chats={chats} inbox={inbox} onChange={onChange} />
    </section>
  )
}

function SourceStatus({ source, ready }: { source: Source; ready: boolean }) {
  const last = source.checked_until && `Read up to ${clock(source.checked_until, true)}.`
  if (!ready) return <p className="muted">Not being checked. {last}</p>
  if (source.status === 'waiting') return <p className="muted">Checking for the first time…</p>
  if (source.status === 'ok') return <p className="muted">{last}</p>
  return (
    <p className="error">
      {source.last_error} <span className="muted">{last}</span>
    </p>
  )
}

function Setup({ github }: { github: GitHubState }) {
  if (github === 'ready') return null
  if (github === 'needs_local_mode')
    return (
      <p role="note">
        FORGE can check GitHub only when it runs on your own computer in local mode, because it uses your own GitHub token.
      </p>
    )
  return (
    <div role="note">
      <p>
        {github === 'bad_token'
          ? 'The saved GitHub token is an older type that can change things. FORGE needs a fine-grained, read-only one:'
          : 'FORGE needs a read-only GitHub token:'}
      </p>
      <ol>
        <li>
          <a href="https://github.com/settings/personal-access-tokens/new" target="_blank" rel="noreferrer">
            Create a fine-grained token
          </a>
          . Choose your organisation as the resource owner and select only this repo.
        </li>
        <li>Give it read-only access to Contents, Issues and Pull requests.</li>
        <li>
          Add the line <code>GITHUB_WATCH_TOKEN=your token</code> to <code>.env.demo</code> on your PC, then run{' '}
          <code>forge start</code>.
        </li>
      </ol>
      <p className="muted">Never paste the token into a chat or this page.</p>
    </div>
  )
}
