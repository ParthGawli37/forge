import { useQuery } from '@tanstack/react-query'
import { Link, useParams } from 'react-router'
import { api, unwrap, type Schemas } from '../../api/client'
import { queryKeys } from '../../api/queryKeys'
import { ErrorNote } from '../../components/ErrorNote'
import { localTimeZone } from '../activity/time'
import { percent } from '../test-runs/format'

type Report = Schemas['ProjectReportRead']
const LEVEL: Record<string, string> = { warning: 'Needs attention', info: 'Note', good: 'Good news' }
const label = (s: string) => (s.charAt(0).toUpperCase() + s.slice(1)).replaceAll('_', ' ')
const FORMATS = [
  ['xlsx', 'Excel'],
  ['pdf', 'PDF'],
  ['docx', 'Word'],
] as const

/** A project's QA report: findings, headline numbers, run trend and defect flow, from stored data. */
export function ReportPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  const tz = localTimeZone()
  const report = useQuery({
    queryKey: [...queryKeys.report(workspaceId, projectId), tz],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/w/{workspace_id}/projects/{project_id}/report', {
          params: { path: { workspace_id: workspaceId, project_id: projectId }, query: { tz } },
        }),
      ),
  })
  const exportHref = (format: string) =>
    `/api/v1/w/${workspaceId}/projects/${projectId}/report/export?${new URLSearchParams({ format, tz }).toString()}`

  return (
    <section>
      <p>
        <Link to={`/w/${workspaceId}/projects/${projectId}`}>← Project</Link>
      </p>
      <h1>Report{report.data ? `: ${report.data.project_name}` : ''}</h1>
      <ErrorNote error={report.error} />
      {report.isPending && <p className="loading">Loading…</p>}
      {report.data && (
        <>
          <p className="muted">
            Built from this project’s stored cases, runs and defects at{' '}
            {new Date(report.data.generated_at).toLocaleString()}. Draft defects and deprecated cases are left out.
          </p>
          <p className="row">
            Download:{' '}
            {FORMATS.map(([format, name]) => (
              <a key={format} className="button secondary" href={exportHref(format)} download>
                {name}
              </a>
            ))}
          </p>
          <ReportBody report={report.data} />
        </>
      )}
    </section>
  )
}

function ReportBody({ report: r }: { report: Report }) {
  const c = r.cases
  const d = r.defects
  return (
    <>
      <section aria-labelledby="findings">
        <h2 id="findings">Findings</h2>
        {r.insights.length === 0 ? (
          <p className="empty">Nothing to report yet. Add test cases and run them.</p>
        ) : (
          <ul className="list">
            {r.insights.map((i) => (
              <li key={i.text}>
                <strong>{LEVEL[i.level]}:</strong> {i.text}
                {i.reasons.length > 0 && <span className="muted"> (based on {i.reasons.join('; ')})</span>}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="numbers">
        <h2 id="numbers">Headline numbers</h2>
        <dl>
          <dt>Active test cases</dt>
          <dd>{c.active}</dd>
          <dt>Ready</dt>
          <dd>
            {c.ready} ({percent(c.readiness)})
          </dd>
          <dt>Complete (every step has an expected result)</dt>
          <dd>{c.complete}</dd>
          <dt>Ready but never run</dt>
          <dd>{c.never_executed_ready}</dd>
          <dt>Runs in progress</dt>
          <dd>{r.open_runs}</dd>
          <dt>Active defects</dt>
          <dd>{d.active}</dd>
          <dt>Median days to close</dt>
          <dd>{d.median_days_to_close ?? 'n/a'}</dd>
          <dt>Reopen rate</dt>
          <dd>
            {percent(d.reopen_rate)} ({d.reopened} of {d.resolved})
          </dd>
        </dl>
      </section>

      <section aria-labelledby="trend">
        <h2 id="trend">Pass rate in the latest completed runs</h2>
        {r.trend.length === 0 ? (
          <p className="empty">No completed runs yet.</p>
        ) : (
          <div className="table-scroll">
            <table>
              <caption className="muted">Oldest first. Skipped results don’t count toward the pass rate.</caption>
              <thead>
                <tr>
                  <th scope="col">Run</th>
                  <th scope="col">Finished</th>
                  <th scope="col">Executed</th>
                  <th scope="col">Failed</th>
                  <th scope="col">Pass rate</th>
                </tr>
              </thead>
              <tbody>
                {r.trend.map((p, n) => (
                  <tr key={`${p.name}-${n}`}>
                    <th scope="row">
                      {p.name}
                      {p.source === 'playwright' && <span className="muted"> (Playwright)</span>}
                    </th>
                    <td>{new Date(p.finished).toLocaleDateString()}</td>
                    <td>{p.executed}</td>
                    <td>{p.failed}</td>
                    <td>
                      {percent(p.pass_rate)}{' '}
                      {p.pass_rate !== null && (
                        <meter min={0} max={1} low={0.8} high={0.95} optimum={1} value={p.pass_rate} aria-label={`${p.name} pass rate`} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section aria-labelledby="latest">
        <h2 id="latest">Latest result per case</h2>
        {c.active === 0 && <p className="empty">No active test cases yet.</p>}
        <ul className="list">
          {Object.entries(c.last_results).map(([k, v]) => (
            <li key={k}>
              {k === 'not_run' ? 'Not run yet' : label(k)}: {v}
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="defects">
        <h2 id="defects">Defects</h2>
        <h3>Active by severity</h3>
        <ul className="list">
          {Object.entries(d.active_by_severity).map(([k, v]) => (
            <li key={k}>
              {label(k)}: {v}
            </li>
          ))}
        </ul>
        <h3>Opened and closed per week</h3>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th scope="col">Week starting</th>
                <th scope="col">Opened</th>
                <th scope="col">Closed</th>
              </tr>
            </thead>
            <tbody>
              {d.weekly.map((w) => (
                <tr key={w.week_start}>
                  <th scope="row">{new Date(`${w.week_start}T00:00:00`).toLocaleDateString()}</th>
                  <td>{w.opened}</td>
                  <td>{w.closed}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="flaky">
        <h2 id="flaky">Flaky tests in recent runs</h2>
        {r.flaky.length === 0 ? (
          <p className="empty">No flaky or suspect tests in the run history.</p>
        ) : (
          <ul className="list">
            {r.flaky.map((f) => (
              <li key={`${f.title}|${f.browser}`}>
                {f.title}
                {f.browser ? ` (${f.browser})` : ''}: {f.verdict}, score {f.score} of 100
              </li>
            ))}
          </ul>
        )}
        <p>
          <Link to="../flaky" relative="path">
            Open the flaky test radar
          </Link>
        </p>
      </section>
    </>
  )
}
