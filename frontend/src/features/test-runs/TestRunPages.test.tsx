import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import {
  json,
  me,
  mockApi,
  PROJECT,
  renderAt,
  route,
  WS,
} from "../../test/utils";
import { countsLine, percent } from "./format";

const RUN = "55555555-5555-4555-8555-555555555555";
const projectUrl = `/api/v1/w/${WS}/projects/${PROJECT}`;
const runUrl = `/api/v1/w/${WS}/test-runs/${RUN}`;
const counts = (over: Partial<Record<string, number | null>> = {}) => ({
  total: 2,
  untested: 2,
  passed: 0,
  failed: 0,
  blocked: 0,
  skipped: 0,
  executed: 0,
  pass_rate: null,
  ...over,
});
const result = (
  n: number,
  title: string,
  steps: { id: string; action: string; expected: string }[] = [],
) => ({
  id: `r${n}`,
  test_case_id: `c${n}`,
  position: n,
  title,
  preconditions: "",
  steps,
  priority: "high",
  suite_name: "Smoke",
  status: "untested",
  step_results: {},
  note: "",
  executed_by: null,
  executed_at: null,
  location: "",
  browser: "",
  duration_ms: null,
  retries: 0,
  flaky: false,
  attachments: [],
});
const run = (status = "open") => ({
  id: RUN,
  project_id: PROJECT,
  name: "Release 1",
  environment: "staging",
  status,
  created_by: me.id,
  created_at: "2026-12-05T10:00:00Z",
  completed_at: null,
  counts: counts(),
  source: "manual",
  tool_version: "",
  build_label: "",
  duration_ms: null,
  flaky: 0,
  results: [
    result(1, "Pay by card", [
      { id: "s1", action: "Pay", expected: "Receipt shown" },
    ]),
    result(2, "Refund"),
  ],
});

describe("test run helpers", () => {
  it("formats pass rate and counts", () => {
    expect(percent(null)).toBe("–");
    expect(percent(0.6667)).toBe("67%");
    expect(countsLine(counts({ executed: 1, passed: 1 }))).toContain(
      "1 of 2 run · 1 passed",
    );
  });
});

describe("test runs pages", () => {
  it("starts a run and opens it", async () => {
    const requests = mockApi(
      route("GET", "/api/v1/auth/me", () => json(me)),
      route("GET", projectUrl, () =>
        json({
          id: PROJECT,
          name: "Checkout",
          description: "",
          created_at: "",
          updated_at: "",
        }),
      ),
      route("GET", `${projectUrl}/test-runs`, () => json([])),
      route("POST", `${projectUrl}/test-runs`, () => json(run(), 201)),
      route("GET", runUrl, () => json(run())),
    );
    renderAt(`/w/${WS}/projects/${PROJECT}/test-runs`);
    const user = userEvent.setup();

    expect(
      await screen.findByText("No runs yet. Start one above."),
    ).toBeDefined();
    await user.type(screen.getByLabelText("Run name"), "Release 1");
    await user.selectOptions(
      screen.getByLabelText("Cases to include"),
      "ready+draft",
    );
    await user.click(screen.getByRole("button", { name: "Start run" }));

    expect(
      await screen.findByRole("heading", { name: "Release 1", level: 1 }),
    ).toBeDefined();
    const post = requests.find((r) => r.method === "POST");
    expect(await post?.json()).toEqual({
      name: "Release 1",
      environment: "",
      statuses: ["ready", "draft"],
    });
  });

  it("records a failed step and result, moves to the next case, and accepts keyboard shortcuts", async () => {
    const bodies: unknown[] = [];
    mockApi(
      route("GET", "/api/v1/auth/me", () => json(me)),
      route("GET", runUrl, () => json(run())),
      route("PATCH", `${runUrl}/results/r1`, async (request) => {
        const body = (await request.json()) as {
          status: string;
          note: string;
          step_results: Record<string, string>;
        };
        bodies.push(body);
        return json({
          ...result(1, "Pay by card", [
            { id: "s1", action: "Pay", expected: "Receipt shown" },
          ]),
          ...body,
        });
      }),
      route("PATCH", `${runUrl}/results/r2`, async (request) => {
        const body = (await request.json()) as { status: string };
        bodies.push(body);
        return json({ ...result(2, "Refund"), ...body });
      }),
    );
    renderAt(`/w/${WS}/projects/${PROJECT}/test-runs/${RUN}`);
    const user = userEvent.setup();

    expect(
      await screen.findByRole("heading", { name: "Pay by card", level: 2 }),
    ).toBeDefined();
    await user.selectOptions(screen.getByLabelText("Step 1 outcome"), "failed");
    await user.type(screen.getByLabelText("Note"), "No receipt");
    await user.click(
      within(screen.getByRole("group", { name: "Record result" })).getByRole(
        "button",
        { name: "Fail" },
      ),
    );

    expect(
      await screen.findByRole("heading", { name: "Refund", level: 2 }),
    ).toBeDefined();
    expect(bodies[0]).toEqual({
      status: "failed",
      note: "No receipt",
      step_results: { s1: "failed" },
    });
    expect(screen.getByText(/1 of 2 run · 0 passed · 1 failed/)).toBeDefined();

    await user.keyboard("p");
    expect(
      await screen.findByText(/2 of 2 run · 1 passed · 1 failed/),
    ).toBeDefined();
    expect(bodies[1]).toMatchObject({ status: "passed" });
    expect(screen.getByText(/pass rate 50%/)).toBeDefined();
  });

  it("a completed run shows reopen and no result buttons", async () => {
    mockApi(
      route("GET", "/api/v1/auth/me", () => json(me)),
      route("GET", runUrl, () => json(run("completed"))),
    );
    renderAt(`/w/${WS}/projects/${PROJECT}/test-runs/${RUN}`);

    expect(
      await screen.findByRole("button", { name: "Reopen run" }),
    ).toBeDefined();
    expect(screen.queryByRole("group", { name: "Record result" })).toBeNull();
    expect(
      screen.getByText("This run is completed. Reopen it to change results."),
    ).toBeDefined();
  });

  it("imports a Playwright report and links to the drafts", async () => {
    const forms: FormData[] = [];
    mockApi(
      route("GET", "/api/v1/auth/me", () => json(me)),
      route("GET", projectUrl, () =>
        json({
          id: PROJECT,
          name: "Checkout",
          description: "",
          created_at: "",
          updated_at: "",
        }),
      ),
      route("GET", `${projectUrl}/test-runs`, () => json([])),
      route("POST", `${projectUrl}/imports/playwright`, async (request) => {
        forms.push(await request.formData());
        return json(
          {
            test_run_id: RUN,
            run_name: "Nightly",
            created: true,
            counts: { total: 14, passed: 8, failed: 4, blocked: 0, skipped: 2 },
            flaky: 2,
            failure_groups: 2,
            drafts_created: 2,
            already_proposed: 0,
            over_cap: 0,
            warnings: [],
          },
          201,
        );
      }),
    );
    renderAt(`/w/${WS}/projects/${PROJECT}/test-runs`);
    const user = userEvent.setup();

    const file = new File(["{}"], "results.json", { type: "application/json" });
    await user.upload(await screen.findByLabelText("Report file"), file);
    await user.type(
      screen.getByLabelText("Build or commit (optional)"),
      "1.4.2",
    );
    await user.click(screen.getByRole("button", { name: "Import report" }));

    const status = await screen.findByRole("status", { name: "Import result" });
    expect(
      within(status).getByText(
        /14 tests, 8 passed, 4 failed, 2 skipped, 2 flaky/,
      ),
    ).toBeDefined();
    expect(
      within(status)
        .getByRole("link", { name: "Review draft defects" })
        .getAttribute("href"),
    ).toBe(`/w/${WS}/projects/${PROJECT}/defects/drafts`);
    expect(forms[0].get("build_label")).toBe("1.4.2");
    expect(forms[0].get("file")).toBeTruthy();
  });

  it("imports FORGE agent runs from a ZIP", async () => {
    const forms: FormData[] = [];
    mockApi(
      route("GET", "/api/v1/auth/me", () => json(me)),
      route("GET", projectUrl, () =>
        json({
          id: PROJECT,
          name: "Society",
          description: "",
          created_at: "",
          updated_at: "",
        }),
      ),
      route("GET", `${projectUrl}/test-runs`, () => json([])),
      route("POST", `${projectUrl}/imports/forge-agent`, async (request) => {
        forms.push(await request.formData());
        return json(
          {
            test_run_id: RUN,
            run_name: "Owner checks",
            created: true,
            counts: { total: 2, passed: 1, failed: 1, blocked: 0, skipped: 0 },
            flaky: 0,
            failure_groups: 1,
            drafts_created: 1,
            already_proposed: 0,
            over_cap: 0,
            warnings: [],
          },
          201,
        );
      }),
    );
    renderAt(`/w/${WS}/projects/${PROJECT}/test-runs`);
    const user = userEvent.setup();

    await user.click(
      await screen.findByRole("radio", { name: "FORGE agent runs" }),
    );
    expect(screen.getByText(/forge-agent pack/)).toBeDefined();
    const file = new File(["PK"], "forge-runs.zip", {
      type: "application/zip",
    });
    await user.upload(screen.getByLabelText("Runs ZIP or report.json"), file);
    await user.click(screen.getByRole("button", { name: "Import report" }));

    const status = await screen.findByRole("status", { name: "Import result" });
    expect(
      within(status).getByText(/2 scenarios, 1 passed, 1 failed/),
    ).toBeDefined();
    expect(
      within(status).getByRole("link", { name: "Review draft defects" }),
    ).toBeDefined();
    expect(forms).toHaveLength(1);
    expect(forms[0].get("file")).toBeTruthy();
  });

  it("imports Java and Python test results", async () => {
    const forms: FormData[] = [];
    mockApi(
      route("GET", "/api/v1/auth/me", () => json(me)),
      route("GET", projectUrl, () =>
        json({
          id: PROJECT,
          name: "Society",
          description: "",
          created_at: "",
          updated_at: "",
        }),
      ),
      route("GET", `${projectUrl}/test-runs`, () => json([])),
      route("POST", `${projectUrl}/imports/xunit`, async (request) => {
        forms.push(await request.formData());
        return json(
          {
            test_run_id: RUN,
            run_name: "JUnit XML run",
            created: true,
            counts: { total: 3, passed: 1, failed: 1, blocked: 0, skipped: 1 },
            flaky: 0,
            failure_groups: 1,
            drafts_created: 1,
            already_proposed: 0,
            over_cap: 0,
            warnings: [],
          },
          201,
        );
      }),
    );
    renderAt(`/w/${WS}/projects/${PROJECT}/test-runs`);
    const user = userEvent.setup();

    await user.click(
      await screen.findByRole("radio", {
        name: "Java and Python test results",
      }),
    );
    expect(screen.getByText(/forge-agent suite maven/)).toBeDefined();
    const file = new File(["<testsuite/>"], "TEST-CheckoutTest.xml", {
      type: "text/xml",
    });
    await user.upload(screen.getByLabelText("Result file or ZIP"), file);
    await user.click(screen.getByRole("button", { name: "Import report" }));

    const status = await screen.findByRole("status", { name: "Import result" });
    expect(
      within(status).getByText(/3 tests, 1 passed, 1 failed, 1 skipped/),
    ).toBeDefined();
    expect(forms).toHaveLength(1);
  });
});
