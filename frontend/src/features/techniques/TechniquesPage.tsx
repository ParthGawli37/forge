import { useMutation } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { api, unwrap } from '../../api/client'
import { ErrorNote } from '../../components/ErrorNote'
import { parseParameters } from './parameters'

/** Test-design calculators. The same deterministic techniques the assistant uses. */
export function TechniquesPage() {
  return (
    <section>
      <h1>Test design</h1>
      <p className="muted">Deterministic techniques: the same input always gives the same tests.</p>
      <Boundaries />
      <Pairwise />
      <Risk />
    </section>
  )
}

function Boundaries() {
  const [min, setMin] = useState('1')
  const [max, setMax] = useState('100')
  const [step, setStep] = useState('1')
  const run = useMutation({
    mutationFn: async () =>
      unwrap(await api.POST('/api/v1/techniques/boundaries', { body: { min, max, step, three_point: true } })),
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    run.mutate()
  }
  return (
    <form onSubmit={submit} aria-labelledby="bva-title">
      <h2 id="bva-title">Boundary values</h2>
      <div className="row">
        <label>
          Minimum <input inputMode="decimal" value={min} onChange={(e) => setMin(e.target.value)} required />
        </label>
        <label>
          Maximum <input inputMode="decimal" value={max} onChange={(e) => setMax(e.target.value)} required />
        </label>
        <label>
          Step <input inputMode="decimal" value={step} onChange={(e) => setStep(e.target.value)} required />
        </label>
        <button type="submit">Generate boundaries</button>
      </div>
      <ErrorNote error={run.error} />
      {run.data && (
        <ul className="list" aria-label="Boundary values">
          {run.data.map((v) => (
            <li key={v.value}>
              <strong>{v.value}</strong> {v.valid ? 'valid' : 'invalid'} <span className="muted">({v.reason})</span>
            </li>
          ))}
        </ul>
      )}
    </form>
  )
}

function Pairwise() {
  const [text, setText] = useState('browser: chrome, firefox, safari\nos: windows, mac\nlanguage: en, de')
  const run = useMutation({
    mutationFn: async () =>
      unwrap(await api.POST('/api/v1/techniques/pairwise', { body: { parameters: parseParameters(text) } })),
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    run.mutate()
  }
  return (
    <form onSubmit={submit} aria-labelledby="pw-title">
      <h2 id="pw-title">Pairwise combinations</h2>
      <label htmlFor="pw-params">Parameters, one per line (name: value, value)</label>
      <textarea id="pw-params" rows={4} value={text} onChange={(e) => setText(e.target.value)} />
      <div className="row">
        <button type="submit">Generate combinations</button>
      </div>
      <ErrorNote error={run.error} />
      {run.data && (
        <>
          <p>
            {run.data.rows.length} rows cover every pair (all combinations: {run.data.all_combinations}).
          </p>
          <table className="responsive-table">
            <thead>
              <tr>
                {run.data.parameters.map((p) => (
                  <th key={p}>{p}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {run.data.rows.map((row, i) => (
                <tr key={i}>
                  {row.map((v, j) => (
                    <td key={j} data-label={run.data.parameters[j]}>
                      {v}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </form>
  )
}

function Risk() {
  const [likelihood, setLikelihood] = useState(3)
  const [impact, setImpact] = useState(3)
  const run = useMutation({
    mutationFn: async () => unwrap(await api.POST('/api/v1/techniques/risk', { body: { likelihood, impact } })),
  })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    run.mutate()
  }
  const scale = [1, 2, 3, 4, 5]
  return (
    <form onSubmit={submit} aria-labelledby="risk-title">
      <h2 id="risk-title">Risk score</h2>
      <div className="row">
        <label>
          Likelihood
          <select value={likelihood} onChange={(e) => setLikelihood(Number(e.target.value))}>
            {scale.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <label>
          Impact
          <select value={impact} onChange={(e) => setImpact(Number(e.target.value))}>
            {scale.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </label>
        <button type="submit">Score risk</button>
      </div>
      <ErrorNote error={run.error} />
      {run.data && (
        <p role="status">
          Score {run.data.score} ({run.data.level}). {run.data.advice}
        </p>
      )}
    </form>
  )
}
