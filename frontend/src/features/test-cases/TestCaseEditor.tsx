import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type CSSProperties, type FormEvent } from 'react'
import { useNavigate, useParams } from 'react-router'
import { api, unwrap, type Schemas } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { useFx } from '../../components/fx/fxContext'
import { caseStrength } from '../dashboard/stats'

type Step = { key: number; action: string; expected: string }
type Draft = {
  title: string
  preconditions: string
  priority: Schemas['Priority']
  status: Schemas['TestCaseStatus']
  suite_id: string
  steps: Step[]
}

const PRIORITIES: Schemas['Priority'][] = ['low', 'medium', 'high', 'critical']
const STATUSES: Schemas['TestCaseStatus'][] = ['draft', 'ready', 'deprecated']

let nextKey = 1
const blankStep = (): Step => ({ key: nextKey++, action: '', expected: '' })

function toDraft(tc?: Schemas['TestCaseRead']): Draft {
  return {
    title: tc?.title ?? '',
    preconditions: tc?.preconditions ?? '',
    priority: tc?.priority ?? 'medium',
    status: tc?.status ?? 'draft',
    suite_id: tc?.suite_id ?? '',
    steps: tc?.steps.length
      ? tc.steps.map((s) => ({ key: nextKey++, action: s.action, expected: s.expected }))
      : [blankStep()],
  }
}

/** Route wrapper: loads an existing case (edit) or starts blank (new). */
export function TestCaseEditorPage() {
  const { workspaceId = '', caseId } = useParams()
  const existing = useQuery({
    queryKey: queryKeys.testCase(workspaceId, caseId ?? ''),
    enabled: Boolean(caseId),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/test-cases/{test_case_id}', {
          params: { path: { workspace_id: workspaceId, test_case_id: caseId ?? '' } },
        }),
      ),
  })
  if (caseId && existing.isPending) return <p className="loading">Loading…</p>
  if (caseId && existing.error) return <ErrorNote error={existing.error} />
  // key resets the form state when navigating between cases
  return <TestCaseForm key={caseId ?? 'new'} initial={existing.data} />
}

function TestCaseForm({ initial }: { initial?: Schemas['TestCaseRead'] }) {
  const { workspaceId = '', projectId = '' } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const fx = useFx()
  const [draft, setDraft] = useState<Draft>(() => toDraft(initial))
  const strength = caseStrength(draft)
  const backTo = `/w/${workspaceId}/projects/${projectId}`

  const suites = useQuery({
    queryKey: queryKeys.suites(workspaceId, projectId),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}/suites', {
          params: { path: { workspace_id: workspaceId, project_id: projectId } },
        }),
      ),
  })

  const afterWrite = async () => {
    await queryClient.invalidateQueries({ queryKey: queryKeys.testCaseLists(workspaceId, projectId) })
    if (initial) queryClient.removeQueries({ queryKey: queryKeys.testCase(workspaceId, initial.id) })
    await navigate(backTo)
  }

  const save = useMutation({
    mutationFn: async () => {
      const body = {
        title: draft.title.trim(),
        preconditions: draft.preconditions,
        priority: draft.priority,
        status: draft.status,
        suite_id: draft.suite_id || null,
        steps: draft.steps
          .filter((s) => s.action.trim())
          .map((s) => ({ action: s.action.trim(), expected: s.expected.trim() })),
      }
      if (initial) {
        return unwrap(
          await api.PATCH('/api/v1/w/{workspace_id}/test-cases/{test_case_id}', {
            params: { path: { workspace_id: workspaceId, test_case_id: initial.id } },
            body,
          }),
        )
      }
      return unwrap(
        await api.POST('/api/v1/w/{workspace_id}/projects/{project_id}/test-cases', {
          params: { path: { workspace_id: workspaceId, project_id: projectId } },
          body,
        }),
      )
    },
    onSuccess: async (saved) => {
      if (saved.status === 'ready' && initial?.status !== 'ready') {
        fx.celebrate(`+30 XP · “${saved.title}” is ready to run`)
      } else if (!initial) {
        fx.toast(`+10 XP · Test case “${saved.title}” saved`)
      } else {
        fx.toast('Saved')
      }
      await afterWrite()
    },
  })

  const remove = useMutation({
    mutationFn: async (id: string) =>
      unwrap(
        await api.DELETE('/api/v1/w/{workspace_id}/test-cases/{test_case_id}', {
          params: { path: { workspace_id: workspaceId, test_case_id: id } },
        }),
      ),
    onSuccess: afterWrite,
  })

  const set = <K extends keyof Draft>(field: K, value: Draft[K]) =>
    setDraft((d) => ({ ...d, [field]: value }))
  const setStep = (key: number, patch: Partial<Step>) =>
    set(
      'steps',
      draft.steps.map((s) => (s.key === key ? { ...s, ...patch } : s)),
    )
  const moveStep = (index: number, delta: -1 | 1) => {
    const steps = [...draft.steps]
    const [step] = steps.splice(index, 1)
    steps.splice(index + delta, 0, step)
    set('steps', steps)
  }

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (draft.title.trim()) save.mutate()
  }

  return (
    <form className="editor" onSubmit={submit} aria-label="Test case">
      <h1>{initial ? 'Edit test case' : 'New test case'}</h1>
      <label>
        Title
        <input
          value={draft.title}
          maxLength={300}
          required
          onChange={(e) => set('title', e.target.value)}
        />
      </label>
      <label>
        Preconditions
        <textarea
          rows={3}
          value={draft.preconditions}
          onChange={(e) => set('preconditions', e.target.value)}
        />
      </label>
      <div className="row">
        <label>
          Priority
          <select
            value={draft.priority}
            onChange={(e) => set('priority', e.target.value as Draft['priority'])}
          >
            {PRIORITIES.map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>
        <label>
          Status
          <select
            value={draft.status}
            onChange={(e) => set('status', e.target.value as Draft['status'])}
          >
            {STATUSES.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <label>
          Suite
          <select value={draft.suite_id} onChange={(e) => set('suite_id', e.target.value)}>
            <option value="">None</option>
            {suites.data?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="panel strength" aria-live="polite">
        <div className="strength-top">
          <span>Case strength</span>
          <strong>{strength.label}</strong>
        </div>
        <div
          className={strength.score === 1 ? 'meter good' : strength.score < 0.4 ? 'meter weak' : 'meter'}
          role="progressbar"
          aria-label="Case strength"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(strength.score * 100)}
        >
          <i style={{ '--p': strength.score } as CSSProperties} />
        </div>
        {strength.tips.length > 0 && (
          <ul>
            {strength.tips.slice(0, 2).map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        )}
      </div>

      <fieldset>
        <legend>Steps</legend>
        <ol className="steps">
          {draft.steps.map((step, i) => (
            <li key={step.key}>
              <input
                aria-label={`Step ${i + 1} action`}
                placeholder="Action"
                value={step.action}
                onChange={(e) => setStep(step.key, { action: e.target.value })}
              />
              <input
                aria-label={`Step ${i + 1} expected result`}
                placeholder="Expected result"
                value={step.expected}
                onChange={(e) => setStep(step.key, { expected: e.target.value })}
              />
              <button
                type="button"
                aria-label={`Move step ${i + 1} up`}
                disabled={i === 0}
                onClick={() => moveStep(i, -1)}
              >
                ↑
              </button>
              <button
                type="button"
                aria-label={`Move step ${i + 1} down`}
                disabled={i === draft.steps.length - 1}
                onClick={() => moveStep(i, 1)}
              >
                ↓
              </button>
              <button
                type="button"
                aria-label={`Remove step ${i + 1}`}
                onClick={() =>
                  set(
                    'steps',
                    draft.steps.filter((s) => s.key !== step.key),
                  )
                }
              >
                ✕
              </button>
            </li>
          ))}
        </ol>
        <button type="button" onClick={() => set('steps', [...draft.steps, blankStep()])}>
          Add step
        </button>
      </fieldset>

      <ErrorNote error={save.error ?? remove.error} />
      <div className="row">
        <button type="submit" disabled={save.isPending}>
          Save
        </button>
        <button type="button" className="secondary" onClick={() => navigate(backTo)}>
          Cancel
        </button>
        {initial && (
          <button
            type="button"
            className="danger"
            onClick={() => {
              if (window.confirm('Delete this test case?')) remove.mutate(initial.id)
            }}
          >
            Delete
          </button>
        )}
      </div>
    </form>
  )
}
