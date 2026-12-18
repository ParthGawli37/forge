import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type ChangeEvent, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { api, unwrap, type Schemas } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { formatBytes } from '../defects/labels'
import { Highlighted } from '../knowledge/markdown'

type Doc = Schemas['DocumentRead']

const ACCEPT = '.txt,.md,.markdown,.csv,.xlsx,.xlsm,.docx,.pdf'

function fileBody(file: File, fields: Record<string, string> = {}) {
  const data = new FormData()
  data.append('file', file)
  for (const [k, v] of Object.entries(fields)) if (v) data.append(k, v)
  return data
}

function fileUrl(workspaceId: string, documentId: string, version: number) {
  return `/api/v1/w/${workspaceId}/documents/${documentId}/versions/${version}/file`
}

/**
 * Project documents (ADR 0042): requirements, specs and notes kept with every version.
 * FORGE splits each file into passages that remember where they came from, so search
 * results (and AI clients connected over MCP) can cite "Login spec v2, page 3, lines 4-18".
 */
export function DocumentsPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const queryClient = useQueryClient()
  const base = `/w/${workspaceId}/projects/${projectId}`
  const docs = useQuery({
    queryKey: queryKeys.documents(workspaceId, projectId),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}/documents', {
          params: { path: { workspace_id: workspaceId, project_id: projectId } },
        }),
      ),
  })
  const refresh = () => queryClient.invalidateQueries({ queryKey: queryKeys.documentsAll(workspaceId) })

  return (
    <section className="documents">
      <p>
        <Link to={base}>← Project</Link>
      </p>
      <header className="page-head">
        <div>
          <p className="eyebrow">Knowledge</p>
          <h1>Project documents</h1>
          <p className="muted">
            Requirements, specs and notes. Every upload is kept as a version, and search answers with the exact place
            it found the words.
          </p>
        </div>
      </header>
      <Upload workspaceId={workspaceId} projectId={projectId} onDone={refresh} />
      <Search workspaceId={workspaceId} projectId={projectId} />
      <h2>Documents</h2>
      <ErrorNote error={docs.error} />
      {docs.isPending && <p className="loading">Loading documents…</p>}
      {docs.data && docs.data.length === 0 && (
        <p className="empty">No documents yet. Upload a requirement or spec to start.</p>
      )}
      <ul className="list">
        {docs.data?.map((d) => <DocumentItem key={d.id} doc={d} workspaceId={workspaceId} onChange={refresh} />)}
      </ul>
    </section>
  )
}

function Upload({ workspaceId, projectId, onDone }: { workspaceId: string; projectId: string; onDone: () => Promise<void> }) {
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [inputKey, setInputKey] = useState(0)
  const upload = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error('Choose a file first.')
      const data = fileBody(file, { title: title.trim() })
      return unwrap(
        await api.POST('/api/v1/w/{workspace_id}/projects/{project_id}/documents', {
          params: { path: { workspace_id: workspaceId, project_id: projectId } },
          body: { file: '', title: '', note: '' },
          bodySerializer: () => data,
        }),
      )
    },
    onSuccess: async () => {
      setFile(null)
      setTitle('')
      setInputKey((k) => k + 1)
      await onDone()
    },
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    upload.mutate()
  }
  return (
    <form className="card" onSubmit={submit} aria-label="Upload a document">
      <label>
        File (text, Markdown, CSV, Excel, Word or PDF, up to 10 MB)
        <input
          key={inputKey}
          type="file"
          accept={ACCEPT}
          onChange={(e: ChangeEvent<HTMLInputElement>) => setFile(e.target.files?.[0] ?? null)}
        />
      </label>
      <label>
        Title (optional, taken from the file name)
        <input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
      </label>
      <button type="submit" disabled={!file || upload.isPending}>
        {upload.isPending ? 'Reading…' : 'Upload document'}
      </button>
      <ErrorNote error={upload.error} />
      {upload.data && (
        <p role="status">
          Added {upload.data.title}: {upload.data.current.passage_count} passages.
        </p>
      )}
    </form>
  )
}

function Search({ workspaceId, projectId }: { workspaceId: string; projectId: string }) {
  const [text, setText] = useState('')
  const [q, setQ] = useState('')
  const hits = useQuery({
    queryKey: queryKeys.documentSearch(workspaceId, projectId, q),
    enabled: q.length > 0,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/documents/search', {
          params: { path: { workspace_id: workspaceId }, query: { q, project_id: projectId } },
        }),
      ),
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    setQ(text.trim())
  }
  return (
    <section aria-labelledby="doc-search">
      <h2 id="doc-search">Search</h2>
      <form role="search" onSubmit={submit} className="row">
        <label>
          Search the documents
          <input value={text} maxLength={300} onChange={(e) => setText(e.target.value)} placeholder="account locked" />
        </label>
        <button type="submit" disabled={!text.trim()}>
          Search
        </button>
      </form>
      <ErrorNote error={hits.error} />
      {hits.data && hits.data.length === 0 && <p className="empty">Nothing in the current versions matches “{q}”.</p>}
      {hits.data && hits.data.length > 0 && hits.data[0]!.match === 'any' && (
        <p className="muted">No passage has every word; these are the closest matches.</p>
      )}
      <ol className="list">
        {hits.data?.map((h) => (
          <li key={`${h.document_id}-${h.passage}`}>
            <p>
              <strong>{h.citation}</strong>
              {h.heading && <span className="muted"> · {h.heading}</span>}
            </p>
            <p>
              <Highlighted text={h.snippet} />
            </p>
          </li>
        ))}
      </ol>
    </section>
  )
}

function DocumentItem({ doc, workspaceId, onChange }: { doc: Doc; workspaceId: string; onChange: () => Promise<void> }) {
  const [open, setOpen] = useState(false)
  const path = { workspace_id: workspaceId, document_id: doc.id }
  const addVersion = useMutation({
    mutationFn: async (file: File) => {
      const data = fileBody(file)
      return unwrap(
        await api.POST('/api/v1/w/{workspace_id}/documents/{document_id}/versions', {
          params: { path },
          body: { file: '', note: '' },
          bodySerializer: () => data,
        }),
      )
    },
    onSuccess: onChange,
  })
  const remove = useMutation({
    mutationFn: async () => unwrap(await api.DELETE('/api/v1/w/{workspace_id}/documents/{document_id}', { params: { path } })),
    onSuccess: onChange,
  })
  const choose = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      remove.reset()
      addVersion.mutate(file)
    }
    e.target.value = ''
  }
  const v = doc.current
  return (
    <li className="document-card">
      <p>
        <strong>{doc.title}</strong>{' '}
        <span className="muted">
          · v{doc.current_version} · {v.filename} · {formatBytes(v.size_bytes)} · {v.passage_count} passages
        </span>
      </p>
      {v.truncated && <p className="muted">Only the first part of this file was read (it is very long).</p>}
      <p className="row">
        <button type="button" className="secondary" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? `Hide ${doc.title}` : `Read ${doc.title}`}
        </button>
        <a
          className="button secondary"
          href={fileUrl(workspaceId, doc.id, doc.current_version)}
          aria-label={`Download ${doc.title}`}
        >
          Download
        </a>
        <label className="button secondary">
          New version<span className="visually-hidden"> of {doc.title}</span>
          <input type="file" accept={ACCEPT} className="visually-hidden" onChange={choose} disabled={addVersion.isPending} />
        </label>
        <button
          type="button"
          className="secondary"
          disabled={remove.isPending}
          onClick={() => {
            if (window.confirm(`Delete ${doc.title} and all its versions?`)) {
              addVersion.reset()
              remove.mutate()
            }
          }}
        >
          Delete {doc.title}
        </button>
      </p>
      {addVersion.isPending && <p className="loading">Reading the new version…</p>}
      <ErrorNote error={addVersion.error ?? remove.error} />
      {open && <Passages workspaceId={workspaceId} doc={doc} />}
    </li>
  )
}

function Passages({ workspaceId, doc }: { workspaceId: string; doc: Doc }) {
  const passages = useQuery({
    queryKey: queryKeys.documentPassages(workspaceId, doc.id, doc.current_version),
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/documents/{document_id}/passages', {
          params: {
            path: { workspace_id: workspaceId, document_id: doc.id },
            query: { version: doc.current_version, limit: 200 },
          },
        }),
      ),
  })
  if (passages.error) return <ErrorNote error={passages.error} />
  if (!passages.data) return <p className="loading">Loading passages…</p>
  return (
    <ol className="passages" aria-label={`Passages of ${doc.title}`}>
      {passages.data.items.map((p) => (
        <li key={p.ordinal}>
          <p className="muted">
            {p.locator}
            {p.heading && ` · ${p.heading}`}
          </p>
          <pre style={{ whiteSpace: 'pre-wrap' }}>{p.content}</pre>
        </li>
      ))}
      {passages.data.total > passages.data.items.length && (
        <li className="muted">
          Showing the first {passages.data.items.length} of {passages.data.total} passages. Download the file for the rest.
        </li>
      )}
    </ol>
  )
}
