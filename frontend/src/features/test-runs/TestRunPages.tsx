import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api, unwrap, type Schemas } from "../../api/client";
import { queryKeys } from "../../api/queryKeys";
import { ErrorNote } from "../../components/ErrorNote";
import { prefillFromResult } from "../defects/labels";
import { countsLine, percent } from "./format";
import { clearHandoff, handoffKey, peekHandoff } from "../quickstart/handoff";

type Detail = Schemas["TestRunDetailRead"];
type Result = Schemas["TestResultRead"];
type ResultStatus = Result["status"];
type StepOutcome = "passed" | "failed" | "blocked";

const OUTCOMES: { status: ResultStatus; label: string; key: string }[] = [
  { status: "passed", label: "Pass", key: "p" },
  { status: "failed", label: "Fail", key: "f" },
  { status: "blocked", label: "Blocked", key: "b" },
  { status: "skipped", label: "Skip", key: "s" },
];
const STATUS_LABEL: Record<ResultStatus, string> = {
  untested: "Untested",
  passed: "Passed",
  failed: "Failed",
  blocked: "Blocked",
  skipped: "Skipped",
};

/** Start a test run from the project's ready cases and see earlier runs with their pass rate. */
export function TestRunsPage() {
  const { workspaceId = "", projectId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const path = { workspace_id: workspaceId, project_id: projectId };
  const project = useQuery({
    queryKey: queryKeys.project(workspaceId, projectId),
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/w/{workspace_id}/projects/{project_id}", {
          params: { path },
        }),
      ),
  });
  const runs = useQuery({
    queryKey: queryKeys.testRuns(workspaceId, projectId),
    queryFn: async () =>
      unwrap(
        await api.GET(
          "/api/v1/w/{workspace_id}/projects/{project_id}/test-runs",
          { params: { path } },
        ),
      ),
  });
  const [name, setName] = useState("");
  const [environment, setEnvironment] = useState("");
  const [scope, setScope] = useState<"ready" | "ready+draft">("ready");
  const start = useMutation({
    mutationFn: async () =>
      unwrap(
        await api.POST(
          "/api/v1/w/{workspace_id}/projects/{project_id}/test-runs",
          {
            params: { path },
            body: {
              name,
              environment,
              statuses: scope === "ready" ? ["ready"] : ["ready", "draft"],
            },
          },
        ),
      ),
    onSuccess: async (run) => {
      queryClient.setQueryData(queryKeys.testRun(workspaceId, run.id), run);
      await queryClient.invalidateQueries({
        queryKey: queryKeys.testRuns(workspaceId, projectId),
      });
      await queryClient.invalidateQueries({
        queryKey: queryKeys.activityAll(workspaceId),
      });
      await navigate(
        `/w/${workspaceId}/projects/${projectId}/test-runs/${run.id}`,
      );
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim()) start.mutate();
  };

  return (
    <section>
      <p>
        <Link to={`/w/${workspaceId}/projects/${projectId}`}>
          ← {project.data?.name ?? "Project"}
        </Link>
      </p>
      <h1>Test runs</h1>
      <ErrorNote error={project.error ?? runs.error} />

      <form onSubmit={submit} aria-labelledby="new-run">
        <h2 id="new-run">Start a run</h2>
        <p className="muted">
          A run copies the cases as they are now, so later edits never change
          what was executed.
        </p>
        <div className="row">
          <label>
            Run name
            <input
              value={name}
              maxLength={200}
              required
              onChange={(e) => setName(e.target.value)}
              placeholder="Release 1.4 regression"
            />
          </label>
          <label>
            Environment
            <input
              value={environment}
              maxLength={200}
              onChange={(e) => setEnvironment(e.target.value)}
              placeholder="staging, Chrome 131"
            />
          </label>
          <label>
            Cases to include
            <select
              value={scope}
              onChange={(e) => setScope(e.target.value as typeof scope)}
            >
              <option value="ready">Ready cases</option>
              <option value="ready+draft">Ready and draft cases</option>
            </select>
          </label>
        </div>
        <button type="submit" disabled={start.isPending || !name.trim()}>
          Start run
        </button>
        <ErrorNote error={start.error} />
      </form>

      <ReportImport />

      <h2>Earlier runs</h2>
      {runs.data?.length === 0 && (
        <p className="muted">No runs yet. Start one above.</p>
      )}
      <ul className="list">
        {runs.data?.map((r) => (
          <li key={r.id}>
            <Link
              to={`/w/${workspaceId}/projects/${projectId}/test-runs/${r.id}`}
            >
              {r.name}
            </Link>{" "}
            <span className="muted">
              {SOURCE_LABEL[r.source] ?? ""}
              {r.status === "completed" ? "Completed" : "Open"}
              {r.environment ? ` · ${r.environment}` : ""} ·{" "}
              {countsLine(r.counts)} · pass rate {percent(r.counts.pass_rate)}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

const SOURCE_LABEL: Record<string, string> = {
  playwright: "Playwright · ",
  "forge-agent": "Agent · ",
  junit: "JUnit · ",
  testng: "TestNG · ",
  robot: "Robot · ",
  xunit: "Test results · ",
};

const IMPORTS = {
  playwright: {
    choice: "Playwright report",
    fileLabel: "Report file",
    accept: ".json,application/json",
    unit: "tests",
    help: (
      <>
        Create one with{" "}
        <code>npx playwright test --reporter=json &gt; results.json</code>. Each
        distinct failure becomes a draft defect for you to review; nothing
        becomes a defect until you approve it.
      </>
    ),
  },
  xunit: {
    choice: "Java and Python test results",
    fileLabel: "Result file or ZIP",
    accept: ".xml,.zip,text/xml,application/xml,application/zip",
    unit: "tests",
    help: (
      <>
        JUnit XML from Maven, Gradle or <code>pytest --junitxml</code>, TestNG{" "}
        <code>testng-results.xml</code>, or Robot Framework{" "}
        <code>output.xml</code>. Or let the agent run the suite and pack the
        files: <code>forge-agent suite maven</code> (also <code>gradle</code>,{" "}
        <code>pytest</code>, <code>robot</code>). Each distinct failure becomes
        a draft defect with the command to run it again.
      </>
    ),
  },
  "forge-agent": {
    choice: "FORGE agent runs",
    fileLabel: "Runs ZIP or report.json",
    accept: ".zip,.json,application/zip,application/json",
    unit: "scenarios",
    help: (
      <>
        Runs from the FORGE QA agent on your computer. Pack them with{" "}
        <code>forge-agent pack forge-reports -o forge-runs.zip</code> so
        screenshots come along. Each failed scenario becomes a draft defect with
        its screenshot and page errors attached, for you to review.
      </>
    ),
  },
} as const;

/** Upload a Playwright JSON report, JUnit/TestNG/Robot results or forge-agent runs: they
 * become a completed run, and failures become draft defects. */
function ReportImport() {
  const { workspaceId = "", projectId = "" } = useParams();
  const queryClient = useQueryClient();
  const [kind, setKind] = useState<keyof typeof IMPORTS>("playwright");
  const copy = IMPORTS[kind];
  // a report handed over by the quick start is preselected; the user still presses Import
  const handed = handoffKey("playwright", projectId);
  const [file, setFile] = useState<File | null>(() => peekHandoff(handed));
  const [fromQuickStart, setFromQuickStart] = useState(
    () => peekHandoff(handed) !== null,
  );
  useEffect(() => clearHandoff(handed), [handed]);
  const [runName, setRunName] = useState("");
  const [environment, setEnvironment] = useState("");
  const [build, setBuild] = useState("");
  const upload = useMutation({
    mutationFn: async (report: File) => {
      const data = new FormData();
      data.append("file", report);
      data.append("run_name", runName);
      data.append("environment", environment);
      data.append("build_label", build);
      const params = {
        path: { workspace_id: workspaceId, project_id: projectId },
      };
      const body = { file: "", run_name: "", environment: "", build_label: "" };
      return unwrap(
        kind === "playwright"
          ? await api.POST(
              "/api/v1/w/{workspace_id}/projects/{project_id}/imports/playwright",
              {
                params,
                body,
                bodySerializer: () => data,
              },
            )
          : kind === "xunit"
            ? await api.POST(
                "/api/v1/w/{workspace_id}/projects/{project_id}/imports/xunit",
                {
                  params,
                  body,
                  bodySerializer: () => data,
                },
              )
            : await api.POST(
                "/api/v1/w/{workspace_id}/projects/{project_id}/imports/forge-agent",
                {
                  params: {
                    path: { workspace_id: workspaceId, project_id: projectId },
                  },
                  body: {
                    file: "",
                    run_name: "",
                    environment: "",
                    build_label: "",
                  },
                  bodySerializer: () => data,
                },
              ),
      );
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: queryKeys.testRuns(workspaceId, projectId),
      });
      await queryClient.invalidateQueries({
        queryKey: queryKeys.defectLists(workspaceId, projectId),
      });
      await queryClient.invalidateQueries({
        queryKey: queryKeys.activityAll(workspaceId),
      });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (file) upload.mutate(file);
  };
  const done = upload.data;
  return (
    <form onSubmit={submit} aria-labelledby="import-report">
      <h2 id="import-report">Import results</h2>
      <fieldset className="row kind-choice" disabled={upload.isPending}>
        <legend>What are you importing?</legend>
        {(Object.keys(IMPORTS) as (keyof typeof IMPORTS)[]).map((k) => (
          <label key={k} className="choice">
            <input
              type="radio"
              name="import-kind"
              value={k}
              checked={kind === k}
              onChange={() => {
                setKind(k);
                setFile(null);
                setFromQuickStart(false);
                upload.reset();
              }}
            />{" "}
            {IMPORTS[k].choice}
          </label>
        ))}
      </fieldset>
      <p className="muted">{copy.help}</p>
      <div className="row">
        <label>
          {copy.fileLabel}
          <input
            key={kind}
            type="file"
            accept={copy.accept}
            onChange={(e) => {
              setFromQuickStart(false);
              setFile(e.target.files?.[0] ?? null);
            }}
          />
        </label>
        <label>
          Name for the imported run
          <input
            value={runName}
            maxLength={200}
            onChange={(e) => setRunName(e.target.value)}
          />
        </label>
        <label>
          Where it ran (optional)
          <input
            value={environment}
            maxLength={200}
            onChange={(e) => setEnvironment(e.target.value)}
          />
        </label>
        <label>
          Build or commit (optional)
          <input
            value={build}
            maxLength={100}
            onChange={(e) => setBuild(e.target.value)}
          />
        </label>
      </div>
      {fromQuickStart && file && !done && (
        <p className="muted" role="status">
          <strong>{file.name}</strong> is ready from quick start. Add a run name
          if you like, then import it.
        </p>
      )}
      <button type="submit" disabled={!file || upload.isPending}>
        {upload.isPending ? "Importing…" : "Import report"}
      </button>
      <ErrorNote error={upload.error} />
      {done && (
        <div role="status" aria-label="Import result">
          <p>
            {done.created ? "Imported" : "Already imported"}{" "}
            <Link
              to={`/w/${workspaceId}/projects/${projectId}/test-runs/${done.test_run_id}`}
            >
              {done.run_name}
            </Link>
            : {done.counts.total} {copy.unit}, {done.counts.passed} passed,{" "}
            {done.counts.failed} failed, {done.counts.skipped} skipped,{" "}
            {done.flaky} flaky.
          </p>
          {done.created && (
            <p>
              {done.failure_groups} distinct failure(s); {done.drafts_created}{" "}
              new draft defect(s)
              {done.already_proposed
                ? `, ${done.already_proposed} already waiting for review`
                : ""}
              {done.over_cap ? `, ${done.over_cap} not drafted (limit 50)` : ""}
              .{" "}
              {done.drafts_created + done.already_proposed > 0 && (
                <Link
                  to={`/w/${workspaceId}/projects/${projectId}/defects/drafts`}
                >
                  Review draft defects
                </Link>
              )}
            </p>
          )}
          {done.warnings.map((w) => (
            <p key={w} className="muted">
              {w}
            </p>
          ))}
        </div>
      )}
    </form>
  );
}

function typingInField(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target.isContentEditable ||
    ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)
  );
}

/**
 * Execute a run one case at a time: read the steps, mark each step, then record Pass, Fail,
 * Blocked or Skip with a note. Keys P, F, B and S record the selected case and move to the next
 * untested one; J and K move down and up.
 */
export function TestRunPage() {
  const { workspaceId = "", projectId = "", testRunId = "" } = useParams();
  const queryClient = useQueryClient();
  const path = { workspace_id: workspaceId, test_run_id: testRunId };
  const key = queryKeys.testRun(workspaceId, testRunId);
  const run = useQuery({
    queryKey: key,
    queryFn: async () =>
      unwrap(
        await api.GET("/api/v1/w/{workspace_id}/test-runs/{test_run_id}", {
          params: { path },
        }),
      ),
  });
  const results = useMemo(() => run.data?.results ?? [], [run.data]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selected =
    results.find((r) => r.id === selectedId) ??
    results.find((r) => r.status === "untested") ??
    results[0];
  const refresh = async () => {
    await queryClient.invalidateQueries({
      queryKey: queryKeys.testRuns(workspaceId, projectId),
    });
    await queryClient.invalidateQueries({
      queryKey: queryKeys.activityAll(workspaceId),
    });
  };
  const record = useMutation({
    mutationFn: async ({ result, status, note, steps }: Recording) =>
      unwrap(
        await api.PATCH(
          "/api/v1/w/{workspace_id}/test-runs/{test_run_id}/results/{result_id}",
          {
            params: { path: { ...path, result_id: result.id } },
            body: { status, note, step_results: steps },
          },
        ),
      ),
    onSuccess: async (saved) => {
      queryClient.setQueryData<Detail>(key, (old) =>
        old ? withResult(old, saved) : old,
      );
      const next = nextUntested(
        queryClient.getQueryData<Detail>(key)?.results ?? [],
        saved.position,
      );
      if (next) setSelectedId(next.id);
      await refresh();
    },
  });
  const finish = useMutation({
    mutationFn: async (complete: boolean) =>
      unwrap(
        complete
          ? await api.POST(
              "/api/v1/w/{workspace_id}/test-runs/{test_run_id}/complete",
              { params: { path } },
            )
          : await api.POST(
              "/api/v1/w/{workspace_id}/test-runs/{test_run_id}/reopen",
              { params: { path } },
            ),
      ),
    onSuccess: async (detail) => {
      queryClient.setQueryData(key, detail);
      await refresh();
    },
  });

  const open = run.data?.status === "open";
  const move = (delta: number) => {
    const target =
      results[results.findIndex((r) => r.id === selected?.id) + delta];
    if (target) setSelectedId(target.id);
  };

  if (run.error) return <ErrorNote error={run.error} />;
  if (!run.data) return <p className="muted">Loading run…</p>;
  const counts = run.data.counts;
  return (
    <section>
      <p>
        <Link to={`/w/${workspaceId}/projects/${projectId}/test-runs`}>
          ← Test runs
        </Link>
      </p>
      <div className="page-head">
        <h1>{run.data.name}</h1>
        {open ? (
          <button
            type="button"
            onClick={() => finish.mutate(true)}
            disabled={finish.isPending}
          >
            Complete run
          </button>
        ) : (
          <button
            type="button"
            className="secondary"
            onClick={() => finish.mutate(false)}
            disabled={finish.isPending}
          >
            Reopen run
          </button>
        )}
      </div>
      <p className="muted">
        {open ? "Open" : "Completed"}
        {run.data.environment ? ` · ${run.data.environment}` : ""} · pass rate{" "}
        {percent(counts.pass_rate)}
      </p>
      <label>
        Progress: {countsLine(counts)}
        <progress max={counts.total} value={counts.executed} />
      </label>
      <ErrorNote error={finish.error} />

      <div className="run-layout">
        <nav aria-label="Cases in this run">
          <ol className="list">
            {results.map((r) => (
              <li key={r.id}>
                <button
                  type="button"
                  className={r.id === selected?.id ? "" : "secondary"}
                  aria-current={r.id === selected?.id ? "true" : undefined}
                  onClick={() => setSelectedId(r.id)}
                >
                  {r.position}. {r.title}{" "}
                  <span className="muted">· {STATUS_LABEL[r.status]}</span>
                </button>
              </li>
            ))}
          </ol>
        </nav>

        {selected && (
          <CasePanel
            key={selected.id}
            result={selected}
            open={open}
            pending={record.isPending}
            error={record.error}
            onRecord={(status, note, steps) =>
              record.mutate({ result: selected, status, note, steps })
            }
            onMove={move}
            environment={run.data.environment}
            imported={run.data.source !== "manual"}
          />
        )}
      </div>
    </section>
  );
}

type Recording = {
  result: Result;
  status: ResultStatus;
  note: string;
  steps: Record<string, StepOutcome>;
};

type PanelProps = {
  result: Result;
  open: boolean;
  pending: boolean;
  error: unknown;
  onRecord: (
    status: ResultStatus,
    note: string,
    steps: Record<string, StepOutcome>,
  ) => void;
  onMove: (delta: number) => void;
  environment: string;
  /** imported results never had a case, so no "case was deleted" hint */
  imported: boolean;
};

/** One case of the run. Keyed by result id, so its draft note and step marks start fresh per case. */
function CasePanel({
  result,
  open,
  pending,
  error,
  onRecord,
  onMove,
  environment,
  imported,
}: PanelProps) {
  const { workspaceId = "", projectId = "" } = useParams();
  const failed = result.status === "failed" || result.status === "blocked";
  const linked = useQuery({
    queryKey: [
      ...queryKeys.defectLists(workspaceId, projectId),
      "result",
      result.id,
    ],
    enabled: failed,
    queryFn: async () =>
      unwrap(
        await api.GET(
          "/api/v1/w/{workspace_id}/projects/{project_id}/defects",
          {
            params: {
              path: { workspace_id: workspaceId, project_id: projectId },
              query: { test_result_id: result.id },
            },
          },
        ),
      ),
  });
  const [note, setNote] = useState(result.note);
  const [steps, setSteps] = useState<Record<string, StepOutcome>>(
    result.step_results as Record<string, StepOutcome>,
  );
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (
        !open ||
        e.ctrlKey ||
        e.metaKey ||
        e.altKey ||
        typingInField(e.target)
      )
        return;
      const letter = e.key.toLowerCase();
      const outcome = OUTCOMES.find((o) => o.key === letter);
      if (outcome && !pending) {
        e.preventDefault();
        onRecord(outcome.status, note, steps);
      } else if (letter === "j" || letter === "k") {
        onMove(letter === "j" ? 1 : -1);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, pending, note, steps, onRecord, onMove]);

  return (
    <article aria-labelledby="case-title">
      <h2 id="case-title">{result.title}</h2>
      <p className="muted">
        {STATUS_LABEL[result.status]} · {result.priority} priority
        {result.suite_name ? ` · ${result.suite_name}` : ""}
        {result.test_case_id === null && !imported
          ? " · the original case was deleted"
          : ""}
      </p>
      {result.location && (
        <p className="muted">
          Imported: {result.location}
          {result.browser ? ` · ${result.browser}` : ""}
          {result.duration_ms != null ? ` · ${result.duration_ms} ms` : ""}
          {result.retries ? ` · ${result.retries + 1} attempts` : ""}
          {result.flaky ? " · flaky" : ""}
        </p>
      )}
      {result.attachments.length > 0 && (
        <details>
          <summary>
            Attachments on the machine that ran the tests (
            {result.attachments.length})
          </summary>
          <ul>
            {result.attachments.map((a) => (
              <li key={a.path}>
                <code>{a.path}</code>
              </li>
            ))}
          </ul>
        </details>
      )}
      {result.preconditions && (
        <p>
          <strong>Preconditions:</strong> {result.preconditions}
        </p>
      )}
      {result.steps.length > 0 ? (
        <table>
          <thead>
            <tr>
              <th scope="col">#</th>
              <th scope="col">Action</th>
              <th scope="col">Expected result</th>
              <th scope="col">Step outcome</th>
            </tr>
          </thead>
          <tbody>
            {result.steps.map((s, i) => (
              <tr key={s.id}>
                <td data-label="#">{i + 1}</td>
                <td data-label="Action" className="title-cell">
                  {s.action}
                </td>
                <td data-label="Expected">
                  {s.expected || <span className="muted">none written</span>}
                </td>
                <td>
                  <select
                    aria-label={`Step ${i + 1} outcome`}
                    value={steps[s.id] ?? ""}
                    disabled={!open}
                    onChange={(e) => {
                      const value = e.target.value as StepOutcome | "";
                      setSteps((old) => {
                        const copy = { ...old };
                        if (value) copy[s.id] = value;
                        else delete copy[s.id];
                        return copy;
                      });
                    }}
                  >
                    <option value="">Not marked</option>
                    <option value="passed">Passed</option>
                    <option value="failed">Failed</option>
                    <option value="blocked">Blocked</option>
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="muted">
          {result.location
            ? "Automated test: no manual steps."
            : "This case has no steps."}
        </p>
      )}
      <label>
        Note
        <textarea
          value={note}
          maxLength={5000}
          disabled={!open}
          onChange={(e) => setNote(e.target.value)}
          placeholder="What you saw, build number, links"
        />
      </label>
      {open ? (
        <>
          <div className="row" role="group" aria-label="Record result">
            {OUTCOMES.map((o) => (
              <button
                key={o.status}
                type="button"
                className={result.status === o.status ? "" : "secondary"}
                aria-keyshortcuts={o.key.toUpperCase()}
                disabled={pending}
                onClick={() => onRecord(o.status, note, steps)}
              >
                {o.label}
              </button>
            ))}
            {result.status !== "untested" && (
              <button
                type="button"
                className="secondary"
                disabled={pending}
                onClick={() => onRecord("untested", note, steps)}
              >
                Clear result
              </button>
            )}
          </div>
          <p className="muted">
            Keys: P pass, F fail, B blocked, S skip, J and K to move.
          </p>
        </>
      ) : (
        <p className="muted">
          This run is completed. Reopen it to change results.
        </p>
      )}
      <ErrorNote error={error} />
      {failed && (
        <section aria-label="Defects for this result">
          {linked.data?.items.map((d) => (
            <p key={d.id}>
              <Link
                to={`/w/${workspaceId}/projects/${projectId}/defects/${d.id}`}
              >
                {d.key} {d.title}
              </Link>
            </p>
          ))}
          <Link
            className="button secondary"
            to={`/w/${workspaceId}/projects/${projectId}/defects/new?result=${result.id}`}
            state={{
              prefill: prefillFromResult(result, environment, result.note),
            }}
          >
            Report defect
          </Link>
        </section>
      )}
    </article>
  );
}

function withResult(detail: Detail, saved: Result): Detail {
  const results = detail.results.map((r) => (r.id === saved.id ? saved : r));
  const tally = (s: ResultStatus) =>
    results.filter((r) => r.status === s).length;
  const [passed, failed, blocked, skipped, untested] = (
    ["passed", "failed", "blocked", "skipped", "untested"] as const
  ).map(tally);
  const ran = passed + failed + blocked;
  return {
    ...detail,
    results,
    counts: {
      total: results.length,
      untested,
      passed,
      failed,
      blocked,
      skipped,
      executed: results.length - untested,
      pass_rate: ran ? Math.round((passed / ran) * 10000) / 10000 : null,
    },
  };
}

function nextUntested(results: Result[], after: number): Result | undefined {
  return (
    results.find((r) => r.position > after && r.status === "untested") ??
    results.find((r) => r.status === "untested")
  );
}
