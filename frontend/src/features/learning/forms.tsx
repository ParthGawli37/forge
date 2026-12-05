import { useState } from 'react'

/** Answers are plain JSON objects; each form builds the shape its mission's grader expects. */
export type Answers = Record<string, unknown>
export type FormProps = { data: Record<string, unknown>; initial?: Answers; disabled: boolean; onSubmit: (a: Answers) => void }

function Submit({ disabled }: { disabled: boolean }) {
  return (
    <button type="submit" disabled={disabled}>
      Check my answer
    </button>
  )
}

type Row = { key: number; value: string; extra: string }
let next = 1
const row = (value = '', extra = ''): Row => ({ key: next++, value, extra })

function RowsEditor({
  rows,
  setRows,
  valueLabel,
  extraLabel,
  options,
}: {
  rows: Row[]
  setRows: (r: Row[]) => void
  valueLabel: string
  extraLabel: string
  options: Record<string, string>
}) {
  return (
    <>
      <ol className="stack">
        {rows.map((r, i) => (
          <li key={r.key} className="row">
            <label>
              {valueLabel} {i + 1}
              <input value={r.value} maxLength={50} onChange={(e) => setRows(rows.map((x) => (x.key === r.key ? { ...x, value: e.target.value } : x)))} />
            </label>
            <label>
              {extraLabel} {i + 1}
              <select value={r.extra} onChange={(e) => setRows(rows.map((x) => (x.key === r.key ? { ...x, extra: e.target.value } : x)))}>
                {Object.entries(options).map(([v, label]) => (
                  <option key={v} value={v}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <button type="button" className="secondary" aria-label={`Remove ${valueLabel.toLowerCase()} ${i + 1}`} onClick={() => setRows(rows.filter((x) => x.key !== r.key))}>
              Remove
            </button>
          </li>
        ))}
      </ol>
      <button type="button" className="secondary" disabled={rows.length >= 20} onClick={() => setRows([...rows, row('', Object.keys(options)[0])])}>
        Add a value
      </button>
    </>
  )
}

export function ValuesForm({ initial, disabled, onSubmit }: FormProps) {
  const start = (initial?.values as { value: string; accepted: boolean }[] | undefined)?.map((v) => row(v.value, v.accepted ? 'yes' : 'no'))
  const [rows, setRows] = useState<Row[]>(start ?? [row('', 'yes')])
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        onSubmit({ values: rows.filter((r) => r.value.trim()).map((r) => ({ value: r.value.trim(), accepted: r.extra === 'yes' })) })
      }}
    >
      <RowsEditor rows={rows} setRows={setRows} valueLabel="Value" extraLabel="Accepted?" options={{ yes: 'Accepted', no: 'Rejected' }} />
      <Submit disabled={disabled || !rows.some((r) => r.value.trim())} />
    </form>
  )
}

export function PartitionsForm({ data, initial, disabled, onSubmit }: FormProps) {
  const outcomes = (data.outcomes ?? {}) as Record<string, string>
  const first = Object.keys(outcomes)[0] ?? ''
  const start = (initial?.picks as { value: string; expected: string }[] | undefined)?.map((p) => row(p.value, p.expected))
  const [rows, setRows] = useState<Row[]>(start ?? [row('', first)])
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        onSubmit({ picks: rows.filter((r) => r.value.trim()).map((r) => ({ value: r.value.trim(), expected: r.extra })) })
      }}
    >
      <RowsEditor rows={rows} setRows={setRows} valueLabel="Value" extraLabel="Expected outcome" options={outcomes} />
      <Submit disabled={disabled || !rows.some((r) => r.value.trim())} />
    </form>
  )
}

const SEVERITIES = ['trivial', 'minor', 'major', 'critical']
const PRIORITIES = ['low', 'medium', 'high', 'critical']

export function BugReportForm({ initial, disabled, onSubmit }: FormProps) {
  const [f, setF] = useState({
    title: '',
    steps: '',
    expected: '',
    actual: '',
    environment: '',
    severity: 'minor',
    ...(initial as Record<string, string> | undefined),
  })
  const set = (k: keyof typeof f, v: string) => setF((o) => ({ ...o, [k]: v }))
  const area = (k: 'steps' | 'expected' | 'actual', label: string) => (
    <label>
      {label}
      <textarea value={f[k]} maxLength={5000} onChange={(e) => set(k, e.target.value)} />
    </label>
  )
  return (
    <form
      className="stack"
      onSubmit={(e) => {
        e.preventDefault()
        onSubmit(f)
      }}
    >
      <label>
        Title
        <input value={f.title} maxLength={300} onChange={(e) => set('title', e.target.value)} />
      </label>
      {area('steps', 'Steps to reproduce')}
      {area('expected', 'Expected result')}
      {area('actual', 'Actual result')}
      <div className="row">
        <label>
          Environment
          <input value={f.environment} maxLength={300} onChange={(e) => set('environment', e.target.value)} />
        </label>
        <label>
          Severity
          <select value={f.severity} onChange={(e) => set('severity', e.target.value)}>
            {SEVERITIES.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
        </label>
      </div>
      <Submit disabled={disabled || !f.title.trim()} />
    </form>
  )
}

export function RatingsForm({ data, initial, disabled, onSubmit }: FormProps) {
  const scenarios = (data.scenarios ?? {}) as Record<string, string>
  const start = Object.fromEntries(
    ((initial?.ratings as { id: string; severity: string; priority: string }[] | undefined) ?? []).map((r) => [r.id, r]),
  )
  const [ratings, setRatings] = useState<Record<string, { severity: string; priority: string }>>(
    Object.fromEntries(Object.keys(scenarios).map((id) => [id, start[id] ?? { severity: 'minor', priority: 'medium' }])),
  )
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        onSubmit({ ratings: Object.entries(ratings).map(([id, r]) => ({ id, ...r })) })
      }}
    >
      <ol className="stack">
        {Object.entries(scenarios).map(([id, text], i) => (
          <li key={id}>
            <p>{text}</p>
            <div className="row">
              <label>
                Severity {i + 1}
                <select value={ratings[id].severity} onChange={(e) => setRatings((o) => ({ ...o, [id]: { ...o[id], severity: e.target.value } }))}>
                  {SEVERITIES.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Priority {i + 1}
                <select value={ratings[id].priority} onChange={(e) => setRatings((o) => ({ ...o, [id]: { ...o[id], priority: e.target.value } }))}>
                  {PRIORITIES.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </select>
              </label>
            </div>
          </li>
        ))}
      </ol>
      <Submit disabled={disabled} />
    </form>
  )
}

const COMBOS = [
  { customer: 'member', order: '50_or_more', label: 'Member, order 50.00 or more' },
  { customer: 'member', order: 'under_50', label: 'Member, order under 50.00' },
  { customer: 'guest', order: '50_or_more', label: 'Guest, order 50.00 or more' },
  { customer: 'guest', order: 'under_50', label: 'Guest, order under 50.00' },
]

export function DecisionTableForm({ data, initial, disabled, onSubmit }: FormProps) {
  const outcomes = (data.outcomes ?? {}) as Record<string, string>
  const start = Object.fromEntries(
    ((initial?.rules as { customer: string; order: string; outcome: string }[] | undefined) ?? []).map((r) => [`${r.customer}|${r.order}`, r.outcome]),
  )
  const [chosen, setChosen] = useState<Record<string, string>>(start)
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        onSubmit({
          rules: COMBOS.filter((c) => chosen[`${c.customer}|${c.order}`]).map((c) => ({
            customer: c.customer,
            order: c.order,
            outcome: chosen[`${c.customer}|${c.order}`],
          })),
        })
      }}
    >
      <table className="responsive-table">
        <thead>
          <tr>
            <th scope="col">Rule</th>
            <th scope="col">Outcome</th>
          </tr>
        </thead>
        <tbody>
          {COMBOS.map((c) => {
            const key = `${c.customer}|${c.order}`
            return (
              <tr key={key}>
                <td data-label="Rule" className="title-cell">
                  {c.label}
                </td>
                <td data-label="Outcome">
                  <select aria-label={`Outcome for ${c.label}`} value={chosen[key] ?? ''} onChange={(e) => setChosen((o) => ({ ...o, [key]: e.target.value }))}>
                    <option value="">Choose</option>
                    {Object.entries(outcomes).map(([v, label]) => (
                      <option key={v} value={v}>
                        {label}
                      </option>
                    ))}
                  </select>
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <Submit disabled={disabled || Object.keys(chosen).length === 0} />
    </form>
  )
}

const PW_QUESTIONS = {
  kind: { label: 'What kind of failure is it?', options: { timeout: 'Timeout', assertion: 'Assertion', navigation: 'Navigation', flaky: 'Flaky test' } },
  cause: {
    label: 'What is the likely cause?',
    options: {
      selector_changed: 'The button’s selector changed',
      wrong_total: 'The total is wrong',
      server_down: 'The server is down',
      slow_network: 'The network is slow',
    },
  },
  next_step: {
    label: 'What should you do next?',
    options: {
      update_locator: 'Update the locator in the test',
      report_defect: 'Report a defect in the app',
      rerun: 'Rerun until it passes',
      increase_timeout: 'Increase the timeout',
    },
  },
} as const

export function PlaywrightForm({ initial, disabled, onSubmit }: FormProps) {
  const [answers, setAnswers] = useState<Record<string, string>>((initial as Record<string, string>) ?? {})
  const complete = Object.keys(PW_QUESTIONS).every((k) => answers[k])
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        onSubmit(answers)
      }}
    >
      {Object.entries(PW_QUESTIONS).map(([key, q]) => (
        <fieldset key={key}>
          <legend>{q.label}</legend>
          {Object.entries(q.options).map(([value, label]) => (
            <label key={value} className="choice">
              <input type="radio" name={key} value={value} checked={answers[key] === value} onChange={() => setAnswers((o) => ({ ...o, [key]: value }))} /> {label}
            </label>
          ))}
        </fieldset>
      ))}
      <Submit disabled={disabled || !complete} />
    </form>
  )
}
