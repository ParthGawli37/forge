import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type ChangeEvent, type FormEvent } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router'
import { api, unwrap, type Schemas } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import {
  ACTIVE,
  actionLabel,
  attachmentUrl,
  DONE,
  formatBytes,
  needsNote,
  PRIORITIES,
  SEVERITIES,
  STATUS_LABEL,
  takesBuild,
  type DefectPrefill,
  type DefectStatus,
  type Severity,
} from './labels'

type Defect = Schemas['DefectRead']
type Fields = {
  title: string
  description: string
  steps_to_reproduce: string
  expected_result: string
  actual_result: string
  environment: string
  severity: Severity
  priority: Schemas['Priority']
  assignee_id: string
}

const VIEWS = { active: ACTIVE, done: DONE, all: [] as DefectStatus[] } as const
type View = keyof typeof VIEWS

function useMembers(workspaceId: string) {
  return useQuery({
    queryKey: queryKeys.members(workspaceId),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/members', { params: { path: { workspace_id: workspaceId } } })),
  })
}

/** Project defects: active first, filters for severity and a search by title or DEF number. */
export function DefectsPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const path = { workspace_id: workspaceId, project_id: projectId }
  const [view, setView] = useState<View>('active')
  const [severity, setSeverity] = useState<Severity | ''>('')
  const [q, setQ] = useState('')
  const project = useQuery({
    queryKey: queryKeys.project(workspaceId, projectId),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}', { params: { path } })),
  })
  const list = useQuery({
    queryKey: queryKeys.defects(workspaceId, projectId, `${view}|${severity}|${q}`),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}/defects', {
          params: {
            path,
            query: {
              status: VIEWS[view].length ? [...VIEWS[view]] : undefined,
              severity: severity ? [severity] : undefined,
              q: q.trim() || undefined,
              limit: 200,
            },
          },
        }),
      ),
  })
  const members = useMembers(workspaceId)
  const drafts = useDrafts(workspaceId, projectId)
  const nameOf = (id: string | null) => members.data?.find((m) => m.user_id === id)?.display_name ?? ''

  return (
    <section>
      <p>
        <Link to={`/w/${workspaceId}/projects/${projectId}`}>← {project.data?.name ?? 'Project'}</Link>
      </p>
      <div className="page-head">
        <h1>Defects</h1>
        <div className="row">
          {Boolean(drafts.data?.total) && (
            <Link className="button secondary" to={`/w/${workspaceId}/projects/${projectId}/defects/drafts`}>
              Review {drafts.data?.total} draft(s)
            </Link>
          )}
          <Link className="button" to={`/w/${workspaceId}/projects/${projectId}/defects/new`}>
            Report defect
          </Link>
        </div>
      </div>
      <div className="row">
        <label className="filter">
          Show
          <select value={view} onChange={(e) => setView(e.target.value as View)}>
            <option value="active">Needs attention</option>
            <option value="done">Resolved</option>
            <option value="all">All</option>
          </select>
        </label>
        <label className="filter">
          Severity
          <select value={severity} onChange={(e) => setSeverity(e.target.value as Severity | '')}>
            <option value="">Any</option>
            {SEVERITIES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label className="filter">
          Search
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Title or DEF-12" />
        </label>
      </div>
      <ErrorNote error={project.error ?? list.error} />
      {list.data?.items.length === 0 && <p className="muted">No defects match.</p>}
      {Boolean(list.data?.items.length) && (
        <table className="responsive-table">
          <thead>
            <tr>
              <th scope="col">Key</th>
              <th scope="col">Title</th>
              <th scope="col">Severity</th>
              <th scope="col">Priority</th>
              <th scope="col">Status</th>
              <th scope="col">Assignee</th>
            </tr>
          </thead>
          <tbody>
            {list.data?.items.map((d) => (
              <tr key={d.id}>
                <td data-label="Key">{d.key}</td>
                <td data-label="Title" className="title-cell">
                  <Link to={`/w/${workspaceId}/projects/${projectId}/defects/${d.id}`}>{d.title}</Link>
                </td>
                <td data-label="Severity">{d.severity}</td>
                <td data-label="Priority">{d.priority}</td>
                <td data-label="Status">
                  {STATUS_LABEL[d.status]}
                  {d.reopen_count > 0 ? ` (reopened ${d.reopen_count}×)` : ''}
                </td>
                <td data-label="Assignee">{nameOf(d.assignee_id) || <span className="muted">nobody</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {list.data && list.data.total > list.data.items.length && (
        <p className="muted">
          Showing the newest {list.data.items.length} of {list.data.total}. Narrow the filters to see others.
        </p>
      )}
    </section>
  )
}

function useDrafts(workspaceId: string, projectId: string) {
  return useQuery({
    queryKey: queryKeys.defects(workspaceId, projectId, 'drafts'),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}/defects', {
          params: { path: { workspace_id: workspaceId, project_id: projectId }, query: { status: ['draft'], limit: 200 } },
        }),
      ),
  })
}

type Choice = 'approve' | 'reject' | 'merge'

/**
 * Review draft defects proposed by a Playwright import: approve each as a real defect, reject it,
 * or merge it into an existing defect. One decision for all drafts on the page; all or nothing.
 */
export function DraftReviewPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const queryClient = useQueryClient()
  const drafts = useDrafts(workspaceId, projectId)
  const open = useQuery({
    queryKey: queryKeys.defects(workspaceId, projectId, 'merge-targets'),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}/defects', {
          params: {
            path: { workspace_id: workspaceId, project_id: projectId },
            query: { status: [...ACTIVE, 'deferred'], limit: 200 },
          },
        }),
      ),
  })
  const [choices, setChoices] = useState<Record<string, Choice>>({})
  const [targets, setTargets] = useState<Record<string, string>>({})
  const choiceOf = (d: Schemas['DefectSummaryRead']): Choice => choices[d.id] ?? (d.duplicate_of_id ? 'merge' : 'approve')
  const targetOf = (d: Schemas['DefectSummaryRead']) => targets[d.id] ?? d.duplicate_of_id ?? ''
  const decide = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/projects/{project_id}/defects/drafts/decision', {
          params: { path: { workspace_id: workspaceId, project_id: projectId } },
          body: {
            items: (drafts.data?.items ?? []).map((d) => ({
              id: d.id,
              decision: choiceOf(d),
              merge_into: choiceOf(d) === 'merge' ? targetOf(d) || null : null,
            })),
          },
        }),
      ),
    onSuccess: async () => {
      setChoices({})
      setTargets({})
      await queryClient.invalidateQueries({ queryKey: queryKeys.defectLists(workspaceId, projectId) })
      await queryClient.invalidateQueries({ queryKey: queryKeys.activityAll(workspaceId) })
    },
  })
  const items = drafts.data?.items ?? []
  const missingTarget = items.some((d) => choiceOf(d) === 'merge' && !targetOf(d))
  const result = decide.data
  return (
    <section>
      <p>
        <Link to={`/w/${workspaceId}/projects/${projectId}/defects`}>← Defects</Link>
      </p>
      <h1>Review draft defects</h1>
      <p className="muted">
        FORGE grouped failures by their error and location and wrote one draft per distinct failure. Open a draft to
        edit it before deciding.
      </p>
      <ErrorNote error={drafts.error ?? open.error} />
      {result && (
        <p role="status" aria-label="Review result">
          Approved {result.approved.length}, merged {result.merged.length}, rejected {result.rejected.length}.
        </p>
      )}
      {drafts.data && items.length === 0 && <p className="muted">No drafts waiting for review.</p>}
      {items.length > 0 && (
        <>
          <ul className="list">
            {items.map((d) => (
              <li key={d.id}>
                <p>
                  <Link to={`/w/${workspaceId}/projects/${projectId}/defects/${d.id}`}>
                    {d.key} {d.title}
                  </Link>{' '}
                  <span className="muted">
                    · {d.severity} severity · {d.priority} priority
                  </span>
                </p>
                <div className="row">
                  <label>
                    Decision for {d.key}
                    <select value={choiceOf(d)} onChange={(e) => setChoices((c) => ({ ...c, [d.id]: e.target.value as Choice }))}>
                      <option value="approve">Approve as a new defect</option>
                      <option value="merge">Merge into an existing defect</option>
                      <option value="reject">Reject</option>
                    </select>
                  </label>
                  {choiceOf(d) === 'merge' && (
                    <label>
                      Merge {d.key} into
                      <select value={targetOf(d)} onChange={(e) => setTargets((t) => ({ ...t, [d.id]: e.target.value }))}>
                        <option value="">Choose a defect</option>
                        {open.data?.items.map((o) => (
                          <option key={o.id} value={o.id}>
                            {o.key} {o.title}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </div>
                {d.duplicate_of_id && (
                  <p className="muted">Same failure signature as an open defect, so merge is suggested.</p>
                )}
              </li>
            ))}
          </ul>
          <button type="button" disabled={decide.isPending || missingTarget} onClick={() => decide.mutate()}>
            Submit decisions for {items.length} draft(s)
          </button>
          {missingTarget && <p className="muted">Choose a defect for every merge.</p>}
        </>
      )}
      <ErrorNote error={decide.error} />
    </section>
  )
}

function blank(prefill?: DefectPrefill): Fields {
  return {
    title: '',
    description: '',
    steps_to_reproduce: '',
    expected_result: '',
    actual_result: '',
    environment: '',
    severity: 'minor',
    priority: 'medium',
    assignee_id: '',
    ...prefill,
  }
}

function fromDefect(d: Defect): Fields {
  return {
    title: d.title,
    description: d.description,
    steps_to_reproduce: d.steps_to_reproduce,
    expected_result: d.expected_result,
    actual_result: d.actual_result,
    environment: d.environment,
    severity: d.severity,
    priority: d.priority,
    assignee_id: d.assignee_id ?? '',
  }
}

/** The shared defect form with severity and duplicate suggestions (never applied on their own). */
function DefectForm({
  initial,
  excludeId,
  submitLabel,
  pending,
  error,
  onSubmit,
}: {
  initial: Fields
  excludeId?: string
  submitLabel: string
  pending: boolean
  error: unknown
  onSubmit: (fields: Fields) => void
}) {
  const { workspaceId = '', projectId = '' } = useParams()
  const [fields, setFields] = useState(initial)
  const members = useMembers(workspaceId)
  const set = <K extends keyof Fields>(key: K, value: Fields[K]) => setFields((f) => ({ ...f, [key]: value }))
  const triage = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/projects/{project_id}/defects/triage', {
          params: { path: { workspace_id: workspaceId, project_id: projectId } },
          body: {
            title: fields.title,
            actual_result: fields.actual_result,
            description: fields.description,
            exclude_id: excludeId ?? null,
          },
        }),
      ),
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (fields.title.trim()) onSubmit(fields)
  }
  const text = (key: keyof Fields, label: string, hint: string) => (
    <label>
      {label}
      <textarea value={fields[key]} maxLength={20000} placeholder={hint} onChange={(e) => set(key, e.target.value)} />
    </label>
  )

  return (
    <form onSubmit={submit} className="stack">
      <label>
        Title
        <input
          value={fields.title}
          required
          maxLength={300}
          placeholder="What is wrong, where: 'Coupon sets checkout total to 0'"
          onChange={(e) => set('title', e.target.value)}
        />
      </label>
      {text('steps_to_reproduce', 'Steps to reproduce', '1. Open checkout\n2. Apply SAVE10')}
      {text('expected_result', 'Expected result', 'Total drops by 10%')}
      {text('actual_result', 'Actual result', 'Total shows 0.00')}
      {text('description', 'Notes', 'Anything else: frequency, workaround, links')}
      <div className="row">
        <label>
          Environment
          <input value={fields.environment} maxLength={200} placeholder="staging, Chrome 131" onChange={(e) => set('environment', e.target.value)} />
        </label>
        <label>
          Severity
          <select value={fields.severity} onChange={(e) => set('severity', e.target.value as Severity)}>
            {SEVERITIES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
        <label>
          Priority
          <select value={fields.priority} onChange={(e) => set('priority', e.target.value as Schemas['Priority'])}>
            {PRIORITIES.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </label>
        <label>
          Assignee
          <select value={fields.assignee_id} onChange={(e) => set('assignee_id', e.target.value)}>
            <option value="">Nobody</option>
            {members.data?.map((m) => (
              <option key={m.user_id} value={m.user_id}>
                {m.display_name}
              </option>
            ))}
          </select>
        </label>
      </div>

      <section aria-labelledby="triage-help">
        <h2 id="triage-help">Triage help</h2>
        <button type="button" className="secondary" disabled={!fields.title.trim() || triage.isPending} onClick={() => triage.mutate()}>
          Suggest severity and find duplicates
        </button>
        <ErrorNote error={triage.error} />
        {triage.data && (
          <div role="status" aria-label="Triage suggestion">
            <p>
              Suggested severity: <strong>{triage.data.severity}</strong> because {triage.data.reasons.join('; ')}.{' '}
              {triage.data.severity !== fields.severity && (
                <button type="button" className="secondary" onClick={() => set('severity', triage.data.severity)}>
                  Use {triage.data.severity}
                </button>
              )}
            </p>
            {triage.data.duplicates.length ? (
              <>
                <p>These open defects look similar. Check them before reporting a new one:</p>
                <ul>
                  {triage.data.duplicates.map((d) => (
                    <li key={d.id}>
                      <Link to={`/w/${workspaceId}/projects/${projectId}/defects/${d.id}`}>
                        {d.key} {d.title}
                      </Link>{' '}
                      <span className="muted">
                        · {STATUS_LABEL[d.status]} · {Math.round(d.score * 100)}% word overlap
                      </span>
                    </li>
                  ))}
                </ul>
              </>
            ) : (
              <p className="muted">No similar open defects in this project.</p>
            )}
          </div>
        )}
      </section>

      <button type="submit" disabled={pending || !fields.title.trim()}>
        {submitLabel}
      </button>
      <ErrorNote error={error} />
    </form>
  )
}

function body(fields: Fields) {
  return { ...fields, assignee_id: fields.assignee_id || null }
}

/** Report a defect. From a failed test result, the run page passes the case's steps and the note. */
export function NewDefectPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const location = useLocation()
  const [search] = useSearchParams()
  const prefill = (location.state as { prefill?: DefectPrefill } | null)?.prefill
  const resultId = search.get('result') ?? prefill?.test_result_id ?? null
  const create = useMutation({
    mutationFn: async (fields: Fields) =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/projects/{project_id}/defects', {
          params: { path: { workspace_id: workspaceId, project_id: projectId } },
          body: { ...body(fields), test_result_id: resultId },
        }),
      ),
    onSuccess: async (defect) => {
      queryClient.setQueryData(queryKeys.defect(workspaceId, defect.id), defect)
      await queryClient.invalidateQueries({ queryKey: queryKeys.defectLists(workspaceId, projectId) })
      await queryClient.invalidateQueries({ queryKey: queryKeys.activityAll(workspaceId) })
      await navigate(`/w/${workspaceId}/projects/${projectId}/defects/${defect.id}`)
    },
  })
  return (
    <section>
      <p>
        <Link to={`/w/${workspaceId}/projects/${projectId}/defects`}>← Defects</Link>
      </p>
      <h1>Report defect</h1>
      {resultId && <p className="muted">Linked to the failed test result it came from.</p>}
      <DefectForm initial={blank(prefill)} submitLabel="Report defect" pending={create.isPending} error={create.error} onSubmit={(f) => create.mutate(f)} />
    </section>
  )
}

/** One defect: details, life cycle actions (with note and build), evidence, and editing. */
export function DefectPage() {
  const { workspaceId = '', projectId = '', defectId = '' } = useParams()
  const queryClient = useQueryClient()
  const path = { workspace_id: workspaceId, defect_id: defectId }
  const key = queryKeys.defect(workspaceId, defectId)
  const defect = useQuery({
    queryKey: key,
    queryFn: async () => unwrap(await api.GET('/api/v1/w/{workspace_id}/defects/{defect_id}', { params: { path } })),
  })
  const members = useMembers(workspaceId)
  const [editing, setEditing] = useState(false)
  const saved = async (d: Defect) => {
    queryClient.setQueryData(key, d)
    await queryClient.invalidateQueries({ queryKey: queryKeys.defectLists(workspaceId, projectId) })
    await queryClient.invalidateQueries({ queryKey: queryKeys.activityAll(workspaceId) })
  }
  const update = useMutation({
    mutationFn: async (fields: Fields) =>
      unwrap(await api.PATCH('/api/v1/w/{workspace_id}/defects/{defect_id}', { params: { path }, body: body(fields) })),
    onSuccess: async (d) => {
      setEditing(false)
      await saved(d)
    },
  })

  if (defect.error) return <ErrorNote error={defect.error} />
  if (!defect.data) return <p className="loading">Loading…</p>
  const d = defect.data
  const nameOf = (id: string | null) => members.data?.find((m) => m.user_id === id)?.display_name
  const section = (label: string, value: string) =>
    value ? (
      <>
        <h3>{label}</h3>
        <p style={{ whiteSpace: 'pre-wrap' }}>{value}</p>
      </>
    ) : null

  return (
    <section>
      <p>
        <Link to={`/w/${workspaceId}/projects/${projectId}/defects`}>← Defects</Link>
      </p>
      <h1>
        {d.key} {d.title}
      </h1>
      <p className="muted">
        <span role="status" aria-label="Defect status">
          {STATUS_LABEL[d.status]}
        </span>{' '}
        · {d.severity} severity · {d.priority} priority · assigned to {nameOf(d.assignee_id) ?? 'nobody'}
        {d.environment ? ` · ${d.environment}` : ''}
        {d.fixed_in ? ` · fixed in ${d.fixed_in}` : ''}
        {d.verified_in ? ` · verified in ${d.verified_in}` : ''}
        {d.reopen_count ? ` · reopened ${d.reopen_count}×` : ''}
      </p>

      <Transitions defect={d} onDone={saved} />

      {editing ? (
        <>
          <h2>Edit</h2>
          <DefectForm initial={fromDefect(d)} excludeId={d.id} submitLabel="Save changes" pending={update.isPending} error={update.error} onSubmit={(f) => update.mutate(f)} />
          <button type="button" className="secondary" onClick={() => setEditing(false)}>
            Cancel
          </button>
        </>
      ) : (
        <>
          <button type="button" className="secondary" onClick={() => setEditing(true)}>
            Edit details
          </button>
          {section('Steps to reproduce', d.steps_to_reproduce)}
          {section('Expected result', d.expected_result)}
          {section('Actual result', d.actual_result)}
          {section('Notes', d.description)}
          {section('Last decision note', d.resolution_note)}
        </>
      )}

      <Evidence defect={d} onChange={() => queryClient.invalidateQueries({ queryKey: key })} />
    </section>
  )
}

function Transitions({ defect, onDone }: { defect: Defect; onDone: (d: Defect) => Promise<void> }) {
  const { workspaceId = '' } = useParams()
  const [note, setNote] = useState('')
  const [build, setBuild] = useState('')
  const move = useMutation({
    mutationFn: async (to: DefectStatus) =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/defects/{defect_id}/transition', {
          params: { path: { workspace_id: workspaceId, defect_id: defect.id } },
          body: { to, note, build },
        }),
      ),
    onSuccess: async (d) => {
      setNote('')
      setBuild('')
      await onDone(d)
    },
  })
  const options = defect.allowed_transitions
  const noteMissing = (to: DefectStatus) => needsNote(to) && !note.trim()
  return (
    <section aria-labelledby="next-step">
      <h2 id="next-step">Next step</h2>
      <div className="row">
        <label>
          Note
          <input value={note} maxLength={2000} onChange={(e) => setNote(e.target.value)} placeholder="Why, or what changed" />
        </label>
        {options.some(takesBuild) && (
          <label>
            Build
            <input value={build} maxLength={100} onChange={(e) => setBuild(e.target.value)} placeholder="1.4.2" />
          </label>
        )}
      </div>
      <div className="row" role="group" aria-label="Move defect">
        {options.map((to) => (
          <button
            key={to}
            type="button"
            className={to === 'rejected' || to === 'deferred' ? 'secondary' : ''}
            disabled={move.isPending || noteMissing(to)}
            title={noteMissing(to) ? 'Write a note saying why first' : undefined}
            onClick={() => move.mutate(to)}
          >
            {actionLabel(defect.status, to)}
          </button>
        ))}
      </div>
      {options.some(needsNote) && <p className="muted">Rejecting or deferring needs a note, so the decision can be revisited.</p>}
      <ErrorNote error={move.error} />
    </section>
  )
}

function LogPreview({ url }: { url: string }) {
  const text = useQuery({
    queryKey: ['log', url],
    queryFn: async () => {
      const response = await fetch(new Request(new URL(url, window.location.href), { credentials: 'same-origin' }))
      if (!response.ok) throw new Error('Could not load the log.')
      return response.text()
    },
  })
  if (text.error) return <ErrorNote error={text.error} />
  return <pre style={{ whiteSpace: 'pre-wrap', overflowX: 'auto', maxHeight: '20rem' }}>{text.data ?? 'Loading…'}</pre>
}

function Evidence({ defect, onChange }: { defect: Defect; onChange: () => Promise<void> }) {
  const { workspaceId = '' } = useParams()
  const path = { workspace_id: workspaceId, defect_id: defect.id }
  const upload = useMutation({
    mutationFn: async (file: File) => {
      const data = new FormData()
      data.append('file', file)
      return unwrap(
        await api.POST('/api/v1/w/{workspace_id}/defects/{defect_id}/attachments', {
          params: { path },
          body: { file: '' },
          bodySerializer: () => data,
        }),
      )
    },
    onSuccess: onChange,
  })
  const remove = useMutation({
    mutationFn: async (attachmentId: string) =>
      unwrap(
        await api.DELETE('/api/v1/w/{workspace_id}/defects/{defect_id}/attachments/{attachment_id}', {
          params: { path: { ...path, attachment_id: attachmentId } },
        }),
      ),
    onSuccess: onChange,
  })
  const choose = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) upload.mutate(file)
    e.target.value = ''
  }
  return (
    <section aria-labelledby="evidence">
      <h2 id="evidence">Evidence</h2>
      <p className="muted">A PNG screenshot (up to 5 MB) or a text log excerpt (up to 64 KB). Up to 10 files.</p>
      <label>
        Add evidence
        <input type="file" accept="image/png,.log,.txt,text/plain" onChange={choose} disabled={upload.isPending} />
      </label>
      <ErrorNote error={upload.error ?? remove.error} />
      {defect.attachments.length === 0 && <p className="muted">No evidence yet.</p>}
      <ul className="list">
        {defect.attachments.map((a) => {
          const url = attachmentUrl(workspaceId, defect.id, a.id)
          return (
            <li key={a.id}>
              <p>
                <a href={url} target="_blank" rel="noreferrer">
                  {a.filename}
                </a>{' '}
                <span className="muted">
                  · {formatBytes(a.size_bytes)}
                  {a.width ? ` · ${a.width}×${a.height}` : ''}
                </span>{' '}
                <button type="button" className="secondary" disabled={remove.isPending} onClick={() => remove.mutate(a.id)}>
                  Remove {a.filename}
                </button>
              </p>
              {a.kind === 'image' ? (
                <img src={url} alt={`Screenshot ${a.filename}`} loading="lazy" style={{ maxWidth: '100%', height: 'auto' }} />
              ) : (
                <LogPreview url={url} />
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
