import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useParams } from 'react-router'
import { api, unwrap, type Schemas } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { useMe } from '../auth/useMe'
import { greeting } from '../dashboard/greeting'
import { PERIODS, periodRange, type PeriodId } from './period'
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
  const topics = data ? groupByTopic(data.items, data.sources) : []
  const lineActions = {
    now: page.dataUpdatedAt,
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
              {(add.error ?? tick.error ?? remove.error) && (
                <ErrorNote error={(add.error ?? tick.error ?? remove.error)!} />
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

            <section className="panel" aria-labelledby="happened">
              <h2 id="happened">What happened</h2>
              {data.items.length > 0 ? <p className="muted">{summarise(data.items)}</p> : <NothingYet sources={data.sources} />}
              {data.total_items > data.items.length && (
                <p className="muted">
                  Showing the newest {data.items.length} of {data.total_items}. Choose a shorter period to see the rest.
                </p>
              )}
              {topics.map((topic) => (
                <TopicCard
                  key={topic.key}
                  topic={topic}
                  withDay={period === 'week'}
                  listed={listed}
                  busy={add.isPending}
                  onAdd={(item) => add.mutate({ title: lineTitle(item), item_id: item.id })}
                />
              ))}
            </section>
          </div>
          <Watching workspaceId={workspaceId} github={data.github} sources={data.sources} onChange={refresh} />
        </div>
      )}
    </>
  )
}

function headline(open: number, sources: Source[]) {
  if (sources.length === 0) return 'Tell FORGE which GitHub repo to watch, and add your own checklist.'
  if (open === 0) return 'Nothing is waiting for you.'
  return open === 1 ? '1 thing needs you.' : `${open} things need you.`
}

const lineTitle = (item: Item) => `${item.topic ? `${item.topic} ` : ''}${item.title}`.slice(0, 300)

function NothingYet({ sources }: { sources: Source[] }) {
  if (sources.length === 0) return <p className="empty">Activity appears here once FORGE watches a repo.</p>
  if (sources.some((s) => s.status === 'error' || s.status === 'waiting'))
    return <p className="empty">Nothing to show yet. FORGE has not been able to check everything: see Watching.</p>
  return <p className="empty">No activity in this period.</p>
}

function ChecklistLine({
  line,
  now,
  onTick,
  onRemove,
  busy,
}: {
  line: Line
  now: number
  onTick: (id: string, done: boolean) => void
  onRemove: (id: string) => void
  busy: boolean
}) {
  const overdue = !line.done_at && line.due_at !== null && Date.parse(line.due_at) < now
  const facts = [line.item?.reason, line.item?.author && `from ${line.item.author}`].filter(Boolean).join(' · ')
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
        <button type="button" className="quiet" disabled={busy} onClick={() => onRemove(line.id)} aria-label={`Remove ${line.title}`}>
          Remove
        </button>
      </p>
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

function TopicCard({
  topic,
  withDay,
  listed,
  busy,
  onAdd,
}: {
  topic: Topic
  withDay: boolean
  listed: Set<string>
  busy: boolean
  onAdd: (item: Item) => void
}) {
  return (
    <article className="topic">
      <h3>
        {topic.topic ? `${topic.topic} ${topic.title}` : 'Other activity'} <span className="muted">{topic.source}</span>
      </h3>
      <ul className="list">
        {topic.items.map((item) => (
          <li key={item.id}>
            <p>
              <time dateTime={item.occurred_at} className="muted">
                {clock(item.occurred_at, withDay)}
              </time>{' '}
              <strong>
                {item.kind === 'comment' ? 'Commented' : `${KIND[item.kind] ?? item.kind} ${item.action}`}
              </strong>
              {item.author && ` · ${item.author}`}
              {item.title !== topic.title && item.kind !== 'comment' && <>: {item.title}</>}
            </p>
            {item.body && <Quote text={item.body} />}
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
        ))}
      </ul>
    </article>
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
  sources,
  onChange,
}: {
  workspaceId: string
  github: GitHubState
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
      <ul className="list" aria-label="Watched repos">
        {sources.map((s) => (
          <li key={s.id}>
            <strong>{s.name}</strong>
            <SourceStatus source={s} ready={github === 'ready'} />
            {stopping === s.id ? (
              <div role="group" aria-label={`Stop watching ${s.name}?`}>
                <p>This also deletes its activity here and the checklist lines made from it. GitHub is not changed.</p>
                <button type="button" className="danger" disabled={stop.isPending} onClick={() => stop.mutate(s.id)}>
                  Stop and delete
                </button>{' '}
                <button type="button" className="secondary" onClick={() => setStopping(null)}>
                  Keep
                </button>
              </div>
            ) : (
              <p>
                <button type="button" className="quiet" disabled={github !== 'ready' || check.isPending} onClick={() => check.mutate(s.id)}>
                  Check now
                </button>{' '}
                <button type="button" className="quiet" onClick={() => setStopping(s.id)}>
                  Stop watching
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
