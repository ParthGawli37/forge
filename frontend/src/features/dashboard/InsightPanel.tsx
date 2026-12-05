import { lazy, Suspense, useState } from 'react'
import { useTyped } from '../../components/fx/motion'
import type { ChartSpec } from './insights'

// The 3D chart is its own chunk: the dashboard paints first, the chart streams in.
const Bars3D = lazy(() => import('./Bars3D'))

const css = (c: [number, number, number]) => `rgb(${c.join(' ')})`

/**
 * Shows the generated QA charts, most urgent first, each with its finding typed out like a
 * console readout. Switching charts regrows the bars. A hidden table carries the same numbers.
 */
export function InsightPanel({ insights }: { insights: ChartSpec[] }) {
  const [chosen, setChosen] = useState<string | null>(null)
  const spec = insights.find((i) => i.id === chosen) ?? insights[0]
  const typed = useTyped(spec?.headline ?? '')

  if (!spec) {
    return (
      <>
        <h2>Live QA insights</h2>
        <p className="empty">Add test cases and FORGE generates risk, coverage and quality charts from them here.</p>
      </>
    )
  }
  return (
    <>
      <div className="panel-head">
        <div>
          <p className="eyebrow">Generated from your test cases</p>
          <h2>{spec.title}</h2>
        </div>
      </div>
      <p className="insight-headline" aria-live="polite">
        <span className="visually-hidden">{spec.headline}</span>
        <span aria-hidden="true">
          {typed}
          <i className="caret" />
        </span>
      </p>
      <div className="insight-tabs" role="group" aria-label="Insights">
        {insights.map((i) => (
          <button key={i.id} type="button" className="secondary" aria-pressed={i.id === spec.id} onClick={() => setChosen(i.id)}>
            {i.severity >= 0.5 && <span className="alert-dot" aria-label="needs attention" />}
            {i.title}
          </button>
        ))}
      </div>
      <ul className="legend" aria-hidden="true">
        {spec.series.map((s) => (
          <li key={s.label}>
            <i style={{ background: css(s.color) }} /> {s.label}
          </li>
        ))}
      </ul>
      <Suspense fallback={<div className="chart-wrap" />}>
        <Bars3D spec={spec} label={spec.title} describedBy="insight-table" />
      </Suspense>
      <p className="hint">Drag, or focus and use the arrow keys, to rotate. Hover a bar to read it.</p>
      <div className="visually-hidden">
        <table id="insight-table">
          <caption>{spec.title}</caption>
          <thead>
            <tr>
              <th />
              {spec.series.map((s) => (
                <th key={s.label}>{s.label}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {spec.rows.map((r, i) => (
              <tr key={r}>
                <th>{r}</th>
                {spec.values[i].map((v, j) => (
                  <td key={j}>{v}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}
