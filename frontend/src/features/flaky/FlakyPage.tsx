import { useState, type CSSProperties } from 'react'
import { Link, useParams } from 'react-router'
import { type Schemas } from '../../api/client'
import { ErrorNote } from '../../components/ErrorNote'
import { Kpi } from '../dashboard/Kpi'
import { useFlakyTests } from './useFlakyTests'

type Finding = Schemas['FlakyFindingRead']
type Filter = 'all' | 'flaky' | 'suspect' | 'failing'
const FILTERS: [Filter, string][] = [
  ['all', 'All'],
  ['flaky', 'Flaky'],
  ['suspect', 'Suspect'],
  ['failing', 'Failing'],
]
const VERDICT: Record<Finding['verdict'], string> = {
  flaky: 'Flaky',
  suspect: 'Suspect',
  failing: 'Failing, not flaky',
  stable: 'Stable',
  insufficient: 'Not enough runs',
}
const ACTION: Record<Finding['recommendation']['action'], string> = {
  quarantine: 'Quarantine and fix',
  investigate: 'Investigate',
  monitor: 'Monitor',
  fix: 'Fix the failure',
  none: '',
}
const OUTCOME: Record<Finding['timeline'][number]['outcome'], string> = {
  passed: 'passed',
  failed: 'failed',
  retried: 'passed on retry',
}

/**
 * Flaky test radar: every test's pass/fail history from stored runs (manual and imported),
 * scored by fixed rules on the server (ADR 0029). Each card shows the score, the evidence
 * behind it, likely causes and what to do next. Nothing here is estimated in the browser.
 */
export function FlakyPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const [filter, setFilter] = useState<Filter>('all')
  const flaky = useFlakyTests(workspaceId, projectId)
  const base = `/w/${workspaceId}/projects/${projectId}`

  return (
    <section className="flaky">
      <p>
        <Link to={base}>← Project</Link>
      </p>
      <header className="page-head">
        <div>
          <p className="eyebrow">Reliability</p>
          <h1>Flaky test radar</h1>
          <p className="muted">
            Tests whose result changes while the code does not. Scored from this project’s last runs, manual and
            imported.
          </p>
        </div>
      </header>
      <ErrorNote error={flaky.error} />
      {flaky.isPending && <p className="loading">Scanning run history…</p>}
      {flaky.data && (
        <>
          <div className="kpis">
            <Kpi label="Flaky" value={flaky.data.counts.flaky} note="score 40 or more" tone="amber" />
            <Kpi label="Suspect" value={flaky.data.counts.suspect} note="score 15 to 39" tone="violet" />
            <Kpi label="Failing" value={flaky.data.counts.failing} note="consistently, not flaky" />
            <Kpi
              label="Stable"
              value={flaky.data.counts.stable}
              note={`of ${flaky.data.analysed} tests analysed`}
              tone="lime"
            />
          </div>
          <HowItWorks rules={flaky.data.rules} insufficient={flaky.data.counts.insufficient} />
          {flaky.data.analysed === 0 ? (
            <p className="empty">
              No executed results yet. <Link to={`${base}/test-runs`}>Run tests or import a Playwright report</Link> to
              build a history.
            </p>
          ) : flaky.data.findings.length === 0 ? (
            <p className="empty good-news" role="status">
              No flaky, suspect or failing tests across {flaky.data.analysed} analysed. Nice and steady.
            </p>
          ) : (
            <>
              <div className="segmented" role="group" aria-label="Show">
                {FILTERS.map(([key, name]) => (
                  <button
                    key={key}
                    type="button"
                    className="secondary"
                    aria-pressed={filter === key}
                    onClick={() => setFilter(key)}
                  >
                    {name}
                  </button>
                ))}
              </div>
              <ul className="flaky-list stagger">
                {flaky.data.findings
                  .filter((f) => filter === 'all' || f.verdict === filter)
                  .map((f) => (
                    <FindingCard key={f.key} finding={f} base={base} />
                  ))}
              </ul>
            </>
          )}
        </>
      )}
    </section>
  )
}

function HowItWorks({ rules, insufficient }: { rules: Schemas['FlakyRulesRead']; insufficient: number }) {
  return (
    <details className="panel how">
      <summary>How the score works</summary>
      <p>
        Each test’s last {rules.window} passed or failed runs give three signals between 0 and 1:{' '}
        <strong>retry</strong> (failed, then passed on a retry), <strong>same build</strong> (passed and failed on one
        build label) and <strong>flip</strong> (result changes beyond the first; one change is a regression or a fix).
        The score is 100 × (1 − (1 − retry)(1 − same build)(1 − flip)): one strong signal is enough.
      </p>
      <p>
        Flaky from {rules.flaky_score}, suspect from {rules.suspect_score}. A test needs {rules.min_executions} runs
        unless it already passed on a retry
        {insufficient > 0 ? `; ${insufficient} test(s) are still building history` : ''}. Confidence grows with runs:
        low under 5, medium under 10, high from 10.
      </p>
    </details>
  )
}

function FindingCard({ finding: f, base }: { finding: Finding; base: string }) {
  const tone = f.verdict === 'flaky' ? 'weak' : f.verdict === 'failing' ? 'fail' : ''
  return (
    <li className={`panel flaky-card verdict-${f.verdict}`}>
      <div className="flaky-top">
        <div>
          <h2 className="flaky-title">
            {f.test_case_id ? <Link to={`${base}/cases/${f.test_case_id}`}>{f.title}</Link> : f.title}
          </h2>
          <p className="muted flaky-meta">
            {f.browser && <span className="chip">{f.browser}</span>}
            {f.location && <span>{f.location}</span>}
            <span>
              {f.passes} passed, {f.failures} failed in {f.executions} run{f.executions === 1 ? '' : 's'}
            </span>
          </p>
        </div>
        <div className="flaky-score">
          <span className={`verdict ${f.verdict}`}>{VERDICT[f.verdict]}</span>
          <p className="flaky-number">
            <strong>{f.score}</strong>
            <span className="muted">/100</span>
          </p>
          <span className="muted">{f.confidence} confidence</span>
        </div>
      </div>
      <div
        className={`meter ${tone}`}
        role="meter"
        aria-label={`${f.title}${f.browser ? ` (${f.browser})` : ''} flakiness score`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={f.score}
      >
        <i style={{ '--p': f.score / 100 } as CSSProperties} />
      </div>
      <OutcomeStrip finding={f} />
      <div className="flaky-body">
        <div>
          <h3>Evidence</h3>
          <ul className="list">
            {f.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
          <Signals signals={f.signals} />
        </div>
        {f.hints.length > 0 && (
          <div>
            <h3>Likely causes</h3>
            <ul className="list">
              {f.hints.map((h) => (
                <li key={h}>{h}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
      {f.recommendation.action !== 'none' && (
        <p className={`next-step ${f.recommendation.action}`}>
          <strong>{ACTION[f.recommendation.action]}:</strong> {f.recommendation.text}
        </p>
      )}
    </li>
  )
}

function OutcomeStrip({ finding: f }: { finding: Finding }) {
  const spoken = f.timeline.map((p) => OUTCOME[p.outcome]).join(', ')
  return (
    <figure className="outcome-strip">
      <figcaption className="visually-hidden">Results, oldest first: {spoken}</figcaption>
      <ol aria-hidden="true">
        {f.timeline.map((p, i) => (
          <li
            key={`${p.run_id}-${i}`}
            className={p.outcome}
            title={`${p.run_name}${p.build ? ` · build ${p.build}` : ''} · ${new Date(p.at).toLocaleString()}: ${OUTCOME[p.outcome]}`}
          />
        ))}
      </ol>
      <p className="hint">
        {f.timeline.length === 1 ? 'Last run.' : `Last ${f.timeline.length} runs, oldest first.`} <span className="key passed">passed</span>{' '}
        <span className="key retried">passed on retry</span> <span className="key failed">failed</span>
      </p>
    </figure>
  )
}

function Signals({ signals }: { signals: Schemas['SignalsRead'] }) {
  const rows: [string, number][] = [
    ['Retry', signals.retry],
    ['Same build', signals.same_build],
    ['Flip', signals.flip],
  ]
  return (
    <dl className="signals">
      {rows.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{Math.round(value * 100)}%</dd>
        </div>
      ))}
    </dl>
  )
}
