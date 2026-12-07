import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useLayoutEffect, useRef, useState, type DragEvent, type FormEvent } from 'react'
import { useNavigate, useParams } from 'react-router'
import { api, unwrap } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { useFx } from '../../components/fx/fxContext'
import { Icon } from '../../components/Icon'
import { useProjects } from '../dashboard/useWorkspaceStats'
import { ACCEPT, classifyFile, describeKind, projectNameFrom, type QuickStartKind } from './fileKind'
import { handOff, handoffKey } from './handoff'

type Picked = { file: File; kind: QuickStartKind }

function size(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

/**
 * Quick start (ADR 0031): drop a file, or browse for one with the system file picker, then
 * choose a new or existing project. The file goes to the existing import page for that kind
 * (test case spreadsheet or Playwright report), where the user previews it and confirms.
 * Nothing is uploaded here, and nothing is saved except a new project when one is asked for.
 */
export function QuickStart() {
  const { workspaceId = '' } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const fx = useFx()
  const projects = useProjects(workspaceId)
  const items = projects.data?.items ?? []
  const input = useRef<HTMLInputElement>(null)
  const ids = useId()
  const [over, setOver] = useState(false)
  const [picked, setPicked] = useState<Picked | null>(null)
  const [problem, setProblem] = useState('')
  const [target, setTarget] = useState<'new' | 'existing'>('new')
  const [name, setName] = useState('')
  const [projectId, setProjectId] = useState('')

  const choose = (files: FileList | null | undefined) => {
    const file = files?.[0]
    if (!file) return
    const verdict = classifyFile(file)
    if (!verdict.ok) {
      setPicked(null)
      setProblem(`${file.name}: ${verdict.message}`)
      return
    }
    setProblem('')
    setPicked({ file, kind: verdict.kind })
    setName(projectNameFrom(file.name))
    if (!items.some((p) => p.id === projectId)) setProjectId(items[0]?.id ?? '')
  }

  // A file dropped anywhere on the page counts too, instead of the browser opening it and
  // leaving FORGE. Only while this panel is on screen and waiting for a file.
  const chooseRef = useRef(choose)
  useLayoutEffect(() => {
    chooseRef.current = choose
  })
  const waiting = picked === null
  useEffect(() => {
    if (!waiting) return
    const hasFiles = (e: globalThis.DragEvent) => Array.from(e.dataTransfer?.types ?? []).includes('Files')
    const onOver = (e: globalThis.DragEvent) => {
      if (hasFiles(e)) e.preventDefault()
    }
    const onDropAnywhere = (e: globalThis.DragEvent) => {
      if (!hasFiles(e)) return
      e.preventDefault()
      chooseRef.current(e.dataTransfer?.files)
    }
    window.addEventListener('dragover', onOver)
    window.addEventListener('drop', onDropAnywhere)
    return () => {
      window.removeEventListener('dragover', onOver)
      window.removeEventListener('drop', onDropAnywhere)
    }
  }, [waiting])

  const start = useMutation({
    mutationFn: async (chosen: Picked) => {
      let id = projectId
      if (target === 'new') {
        const created = unwrap(
          await api.POST('/api/v1/w/{workspace_id}/projects', {
            params: { path: { workspace_id: workspaceId } },
            body: { name: name.trim(), description: `Started from ${chosen.file.name}`.slice(0, 2000) },
          }),
        )
        fx.toast(`+20 XP · Project “${created.name}” is live`)
        await queryClient.invalidateQueries({ queryKey: queryKeys.projects(workspaceId) })
        id = created.id
      }
      return { id, chosen }
    },
    onSuccess: ({ id, chosen }) => {
      handOff(handoffKey(chosen.kind, id), chosen.file)
      const page = chosen.kind === 'cases' ? 'transfer' : 'test-runs'
      void navigate(`/w/${workspaceId}/projects/${id}/${page}`)
    },
  })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (picked) start.mutate(picked)
  }
  const reset = () => {
    setPicked(null)
    setProblem('')
    start.reset()
    if (input.current) input.current.value = ''
  }
  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    e.stopPropagation()
    setOver(false)
    choose(e.dataTransfer.files)
  }
  const dragging = (e: DragEvent) => {
    if (!Array.from(e.dataTransfer.types).includes('Files')) return
    e.preventDefault()
    e.dataTransfer.dropEffect = 'copy'
    setOver(true)
  }

  const isNew = target === 'new' || items.length === 0
  const ready = picked && (isNew ? name.trim().length > 0 : projectId !== '')
  const action = picked?.kind === 'playwright' ? 'open the report import' : 'preview the import'

  return (
    <section className="panel quick-start" aria-labelledby={`${ids}-h`}>
      <div className="panel-head">
        <h2 id={`${ids}-h`}>
          <Icon name="bolt" /> Quick start
        </h2>
        <span className="hint">Start from a file you already have, or create an empty project below.</span>
      </div>

      {!picked && (
        <div
          className={over ? 'drop-zone over' : 'drop-zone'}
          onDragEnter={dragging}
          onDragOver={dragging}
          onDragLeave={() => setOver(false)}
          onDrop={onDrop}
          data-testid="drop-zone"
        >
          <span className="drop-icon" aria-hidden="true">
            <Icon name="folder" />
          </span>
          <p className="drop-title">{over ? 'Let go to use this file' : 'Drag and drop a file here'}</p>
          <p className="hint">Excel or CSV test cases (up to 5 MB), or a Playwright JSON report (up to 20 MB)</p>
          <button type="button" onClick={() => input.current?.click()}>
            <Icon name="search" /> Browse files
          </button>
          <p className="hint">Browse opens your computer’s file picker, where you can search your folders.</p>
          <input
            ref={input}
            className="visually-hidden"
            type="file"
            accept={ACCEPT}
            tabIndex={-1}
            aria-label="Choose a file to start from"
            onChange={(e) => choose(e.target.files)}
          />
        </div>
      )}
      <div aria-live="polite">
        {problem && (
          <p className="error" role="alert">
            {problem}
          </p>
        )}
      </div>

      {picked && (
        <form onSubmit={submit} className="quick-form" aria-label="Start from this file">
          <div className="picked">
            <span className="drop-icon" aria-hidden="true">
              <Icon name={picked.kind === 'cases' ? 'book' : 'flask'} />
            </span>
            <div>
              <p className="picked-name">{picked.file.name}</p>
              <p className="hint">
                {describeKind(picked.kind)} · {size(picked.file.size)}
              </p>
            </div>
            <button type="button" className="ghost" onClick={reset}>
              Choose another file
            </button>
          </div>

          <fieldset className="target">
            <legend>Where should it go?</legend>
            <label className="choice">
              <input type="radio" name={`${ids}-target`} checked={isNew} onChange={() => setTarget('new')} />
              A new project
            </label>
            <label className="choice">
              <input
                type="radio"
                name={`${ids}-target`}
                checked={!isNew}
                disabled={items.length === 0}
                onChange={() => setTarget('existing')}
              />
              An existing project{items.length === 0 ? ' (none yet)' : ''}
            </label>
          </fieldset>

          {isNew ? (
            <label>
              New project name
              <input value={name} maxLength={200} required onChange={(e) => setName(e.target.value)} />
            </label>
          ) : (
            <label>
              Project
              <select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
                {items.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
          )}

          <p className="hint">
            Next you {action}. Nothing from the file is saved until you confirm there.
          </p>
          <button type="submit" disabled={!ready || start.isPending}>
            {start.isPending ? 'Starting…' : isNew ? `Create project and ${action}` : `Continue to ${action}`}
          </button>
          <ErrorNote error={start.error} />
        </form>
      )}
    </section>
  )
}
