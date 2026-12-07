import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type ChangeEvent } from 'react'
import { Link, useParams } from 'react-router'
import { api, unwrap, type Schemas } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { localTimeZone } from '../activity/time'
import { clearHandoff, handoffKey, peekHandoff } from '../quickstart/handoff'

type Preview = Schemas['ImportPreviewRead']
type Mapping = Record<string, number | null>

const FIELD_LABEL: Record<string, string> = {
  title: 'Title (required)',
  preconditions: 'Preconditions',
  steps: 'Steps',
  expected: 'Expected result',
  priority: 'Priority',
  status: 'Status',
  suite: 'Suite',
}
const FORMATS = [
  { value: 'xlsx', label: 'Excel (.xlsx)' },
  { value: 'csv', label: 'CSV (.csv)' },
  { value: 'pdf', label: 'PDF (.pdf)' },
  { value: 'docx', label: 'Word (.docx)' },
]

function form(file: File, mapping: Mapping | null): FormData {
  const data = new FormData()
  data.append('file', file)
  if (mapping) data.append('mapping', JSON.stringify(mapping))
  return data
}

/**
 * Import test cases from Excel or CSV (preview, check the column mapping, then confirm) and
 * download them as Excel, CSV, PDF or Word. Nothing is saved until "Import" is pressed.
 */
export function TransferPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const queryClient = useQueryClient()
  const path = { workspace_id: workspaceId, project_id: projectId }
  const project = useQuery({
    queryKey: queryKeys.project(workspaceId, projectId),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}', { params: { path } })),
  })

  const [format, setFormat] = useState('xlsx')
  const [status, setStatus] = useState('')
  const exportQuery = new URLSearchParams({ format, tz: localTimeZone(), ...(status ? { status } : {}) })
  const exportHref = `/api/v1/w/${workspaceId}/projects/${projectId}/export?${exportQuery.toString()}`

  // a file handed over by the quick start is used straight away (still nothing is saved)
  const handed = handoffKey('cases', projectId)
  const [file, setFile] = useState<File | null>(() => peekHandoff(handed))
  const [fromQuickStart, setFromQuickStart] = useState(() => peekHandoff(handed) !== null)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [done, setDone] = useState<Schemas['ImportResultRead'] | null>(null)
  const check = useMutation({
    mutationFn: async ({ upload, mapping }: { upload: File; mapping: Mapping | null }) =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/projects/{project_id}/imports/preview', {
          params: { path },
          body: { file: '' },
          bodySerializer: () => form(upload, mapping),
        }),
      ),
    onSuccess: setPreview,
  })
  const save = useMutation({
    mutationFn: async ({ upload, mapping }: { upload: File; mapping: Mapping }) =>
      unwrap(
        await api.POST('/api/v1/w/{workspace_id}/projects/{project_id}/imports', {
          params: { path },
          body: { file: '', mapping: '' },
          bodySerializer: () => form(upload, mapping),
        }),
      ),
    onSuccess: async (result) => {
      setDone(result)
      setPreview(null)
      setFile(null)
      await queryClient.invalidateQueries({ queryKey: ['w', workspaceId] })
    },
  })

  useEffect(() => {
    const upload = peekHandoff(handed)
    if (!upload) return
    clearHandoff(handed)
    check.mutate({ upload, mapping: null })
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, for the handed-over file
  }, [handed])

  const choose = (e: ChangeEvent<HTMLInputElement>) => {
    setFromQuickStart(false)
    const upload = e.target.files?.[0] ?? null
    setFile(upload)
    setPreview(null)
    setDone(null)
    save.reset()
    if (upload) check.mutate({ upload, mapping: null })
  }
  const remap = (field: string, value: string) => {
    if (!file || !preview) return
    const mapping = { ...preview.mapping, [field]: value === '' ? null : Number(value) }
    check.mutate({ upload: file, mapping })
  }

  const blocking = preview?.issues.filter((i) => i.blocking) ?? []
  const notes = preview?.issues.filter((i) => !i.blocking) ?? []
  return (
    <section>
      <p>
        <Link to={`/w/${workspaceId}/projects/${projectId}`}>← {project.data?.name ?? 'Project'}</Link>
      </p>
      <h1>Import and export</h1>
      <ErrorNote error={project.error} />

      <section aria-labelledby="export">
        <h2 id="export">Download test cases</h2>
        <div className="row">
          <label>
            Format
            <select value={format} onChange={(e) => setFormat(e.target.value)}>
              {FORMATS.map((f) => (
                <option key={f.value} value={f.value}>
                  {f.label}
                </option>
              ))}
            </select>
          </label>
          <label>
            Which cases
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All</option>
              <option value="ready">Ready</option>
              <option value="draft">Draft</option>
              <option value="deprecated">Deprecated</option>
            </select>
          </label>
          <a className="button" href={exportHref} download>
            Download
          </a>
        </div>
        <p className="muted">Excel and CSV files can be edited and imported again.</p>
      </section>

      <section aria-labelledby="import">
        <h2 id="import">Import from Excel or CSV</h2>
        <p className="muted">
          One row per test case, or one row per step with the title only on the first row. Up to 2,000
          rows and 5 MB. Macro-enabled files are refused. Nothing is saved until you confirm.
        </p>
        <label>
          Spreadsheet file
          <input type="file" accept=".xlsx,.csv" onChange={choose} />
        </label>
        {fromQuickStart && file && (
          <p className="muted">
            Using <strong>{file.name}</strong> from quick start. Choose another file above to replace it.
          </p>
        )}
        {check.isPending && <p role="status">Reading the file…</p>}
        <ErrorNote error={check.error ?? save.error} />
        {done && (
          <p role="status">
            Imported {done.created} test case{done.created === 1 ? '' : 's'}
            {done.suites_created ? ` and created ${done.suites_created} suite(s)` : ''}.{' '}
            <Link to={`/w/${workspaceId}/projects/${projectId}`}>View them</Link>
          </p>
        )}

        {preview && file && (
          <>
            <h3>Columns</h3>
            <p className="muted">
              {preview.filename}
              {preview.sheet ? `, sheet “${preview.sheet}”` : ''}. Check which column holds each field.
            </p>
            <div className="row">
              {preview.fields.map((field) => (
                <label key={field} style={{ minWidth: 0, maxWidth: '100%' }}>
                  {FIELD_LABEL[field] ?? field}
                  <select
                    value={preview.mapping[field] ?? ''}
                    onChange={(e) => remap(field, e.target.value)}
                    style={{ maxWidth: '100%' }}
                  >
                    <option value="">Not used</option>
                    {preview.headers.map((h, i) => (
                      <option key={`${h}-${i}`} value={i}>
                        {h}
                      </option>
                    ))}
                  </select>
                </label>
              ))}
            </div>

            <h3>What will be created</h3>
            <p>
              {preview.total_cases} test case{preview.total_cases === 1 ? '' : 's'} with {preview.total_steps}{' '}
              step{preview.total_steps === 1 ? '' : 's'}
              {preview.new_suites.length > 0 && `; new suites: ${preview.new_suites.join(', ')}`}.
            </p>
            {blocking.length > 0 && (
              <div role="alert">
                <p>Fix these rows first:</p>
                <ul>
                  {blocking.map((i) => (
                    <li key={`${i.row}-${i.message}`}>
                      Row {i.row}: {i.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {notes.length > 0 && (
              <ul className="list" aria-label="Notes">
                {notes.map((i) => (
                  <li key={`${i.row}-${i.message}`} className="muted">
                    Row {i.row}: {i.message}
                  </li>
                ))}
              </ul>
            )}
            <div style={{ overflowX: 'auto' }}>
              <table>
                <caption className="muted">
                  First {Math.min(preview.cases.length, preview.total_cases)} of {preview.total_cases}
                </caption>
                <thead>
                  <tr>
                    <th scope="col">Row</th>
                    <th scope="col">Title</th>
                    <th scope="col">Steps</th>
                    <th scope="col">Priority</th>
                    <th scope="col">Status</th>
                    <th scope="col">Suite</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.cases.map((c) => (
                    <tr key={c.row}>
                      <td>{c.row}</td>
                      <th scope="row">{c.title}</th>
                      <td>{c.steps.length}</td>
                      <td>{c.priority}</td>
                      <td>{c.status}</td>
                      <td>{c.suite || '–'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <button
              type="button"
              disabled={!preview.can_import || save.isPending}
              onClick={() => save.mutate({ upload: file, mapping: preview.mapping })}
            >
              Import {preview.total_cases} test case{preview.total_cases === 1 ? '' : 's'}
            </button>
          </>
        )}
      </section>
    </section>
  )
}
