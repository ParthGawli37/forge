"""forge-agent report parsing and draft text (QA2), using real reports from forge-agent 0.0.1."""

import io
import json
import struct
import zipfile
import zlib
from pathlib import Path
from typing import Any

import pytest

from testforge.agentrun import drafts
from testforge.agentrun.report import AgentReportError, parse, parse_run
from testforge.models import DefectSeverity

FIXTURES = Path(__file__).parents[1] / "fixtures" / "forge_agent"


def failed() -> bytes:
    return (FIXTURES / "failed-report.json").read_bytes()


def passed() -> bytes:
    return (FIXTURES / "passed-report.json").read_bytes()


def png(width: int = 2, height: int = 2) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        crc = zlib.crc32(kind + body)
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x00\x00\x00" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def bundle(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def with_shots(folder: str, report: bytes) -> dict[str, bytes]:
    files = {f"{folder}/report.json": report}
    for step in json.loads(report)["steps"]:
        if step["screenshot"]:
            files[f"{folder}/{step['screenshot']}"] = png()
    return files


def edited(report: bytes, **over: Any) -> bytes:
    data = json.loads(report)
    data.update(over)
    return json.dumps(data).encode()


def test_real_failed_report_parses_steps_and_the_failing_step() -> None:
    run = parse_run(failed())
    assert run.scenario == "Owner sees an overdue penalty"
    assert (run.driver, run.status, len(run.steps)) == ("chrome", "failed", 8)
    assert [s.status for s in run.steps].count("passed") == 6
    step = run.failed_step
    assert step is not None and step.index == 7 and step.action == "expect_text"
    assert step.error == '"Overdue penalty" never appeared'
    assert step.screenshot == "shots/07-expect_text.png"
    assert run.started_at is not None and run.started_at.tzinfo is not None
    assert parse_run(passed()).failed_step is None


def test_plain_report_warns_that_screenshots_need_a_zip() -> None:
    upload = parse(failed())
    assert len(upload.runs) == 1 and upload.runs[0].shots == {}
    assert any("ZIP" in w for w in upload.warnings)
    assert len(upload.sha256) == 64


def test_zip_of_run_folders_keeps_named_screenshots_only() -> None:
    files = with_shots("penalty", failed()) | with_shots("bills", passed())
    files["penalty/report.html"] = b"<html>"
    files["penalty/shots/unrelated.png"] = png()
    upload = parse(bundle(files))
    assert [r.scenario for r in upload.runs] == [
        "Owner sees the family's bills",
        "Owner sees an overdue penalty",
    ]  # sorted by folder name
    penalty = upload.runs[1]
    assert penalty.folder == "penalty" and len(penalty.shots) == 7
    assert "shots/unrelated.png" not in penalty.shots
    assert upload.warnings == []


def test_missing_screenshot_is_a_warning_not_an_error() -> None:
    upload = parse(bundle({"run/report.json": failed()}))
    assert upload.runs[0].shots == {}
    assert len(upload.warnings) == 7 and "is missing" in upload.warnings[0]


@pytest.mark.parametrize("shot", ["../../etc/passwd.png", "/abs/x.png", "shots\\x.png", "a.txt"])
def test_screenshot_paths_that_escape_the_folder_are_ignored(shot: str) -> None:
    data = json.loads(failed())
    data["steps"][0]["screenshot"] = shot
    run = parse_run(json.dumps(data).encode())
    assert run.steps[0].screenshot == ""


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "empty"),
        (b"not json", "valid JSON"),
        (b"[]", "no steps"),
        (b'{"steps": [], "status": "passed"}', "no scenario"),
        (b'{"scenario": "x", "status": "weird", "steps": []}', "no scenario or status"),
        (b"PK\x03\x04broken", "can't be read"),
    ],
)
def test_unreadable_uploads_are_refused_with_a_reason(data: bytes, message: str) -> None:
    with pytest.raises(AgentReportError, match=message):
        parse(data)


def test_bad_step_is_refused() -> None:
    bad = edited(failed(), steps=[{"description": "x", "status": "maybe"}])
    with pytest.raises(AgentReportError, match="Step 1 has an unknown status"):
        parse_run(bad)


def test_zip_without_reports_or_too_big_unpacked_is_refused() -> None:
    with pytest.raises(AgentReportError, match=r"no report\.json"):
        parse(bundle({"notes.txt": b"hi"}))
    big = io.BytesIO()
    with zipfile.ZipFile(big, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("run/report.json", passed())
        archive.writestr("run/pad.bin", b"\0" * (61 * 1024 * 1024))
    with pytest.raises(AgentReportError, match="more than 60 MB"):
        parse(big.getvalue())


def test_secrets_in_errors_are_redacted() -> None:
    data = json.loads(failed())
    data["steps"][6]["error"] = "login said password=hunter2 Bearer abcdefghijklmnop"
    run = parse_run(json.dumps(data).encode())
    assert run.failed_step is not None
    assert (
        "hunter2" not in run.failed_step.error and "abcdefghijklmnop" not in run.failed_step.error
    )


def test_signature_is_stable_across_runs_and_differs_by_step() -> None:
    first = parse_run(failed())
    later = parse_run(edited(failed(), started_at="2026-12-09T10:00:00+00:00", duration_ms=99))
    assert drafts.signature(first) == drafts.signature(later)
    assert drafts.signature(parse_run(passed())) is None
    data = json.loads(failed())
    data["steps"][6]["description"] = 'Expect the page to show "Late fee"'
    assert drafts.signature(parse_run(json.dumps(data).encode())) != drafts.signature(first)


def test_draft_text_names_the_failing_step_and_lists_reproduction_steps() -> None:
    run = parse_run(failed())
    text = drafts.draft_for(run, run_name="Nightly", environment="staging")
    assert (
        text.title
        == '[Assertion] Owner sees an overdue penalty: Expect the page to show "Overdue penalty"'
    )
    assert text.severity == DefectSeverity.MAJOR
    assert text.steps_to_reproduce.splitlines()[0].startswith("1. Open http://127.0.0.1:8765")
    assert len(text.steps_to_reproduce.splitlines()) == 7
    assert text.actual_result == '"Overdue penalty" never appeared'
    assert "staging" in text.description and "Step 7 of 8 failed" in text.description
    assert "owner-pass" not in text.steps_to_reproduce  # the password stays masked


def test_draft_kind_and_evidence_log() -> None:
    data = json.loads(failed())
    data["steps"][6].update(action="click", error='could not find "Pay" on the page')
    data["evidence"] = {"console_errors": ["boom"], "failed_requests": ["GET /x 500"]}
    run = parse_run(json.dumps(data).encode())
    assert drafts.kind(run) == "Element not found"
    log = drafts.evidence_log(run)
    assert "Console errors:\n- boom" in log and "Failed requests:\n- GET /x 500" in log
    with pytest.raises(ValueError, match="failed run"):
        drafts.draft_for(parse_run(passed()), run_name="x", environment="")


def test_an_android_app_that_will_not_launch_is_a_navigation_failure() -> None:
    data = json.loads(failed())
    data["driver"] = "android:127.0.0.1:5555"
    data["steps"][6].update(action="launch", error="Activity not started")
    run = parse_run(json.dumps(data).encode())
    assert drafts.kind(run) == "Navigation"


def test_numbers_in_a_step_keep_failures_apart_but_ids_and_times_do_not() -> None:
    def failing(description: str, error: str) -> bytes:
        data = json.loads(failed())
        data["steps"][6].update(description=description, error=error)
        return json.dumps(data).encode()

    stage1 = parse_run(failing('Click "Stage 1"', "timeout"))
    stage2 = parse_run(failing('Click "Stage 2"', "timeout"))
    assert drafts.signature(stage1) != drafts.signature(stage2)
    a = parse_run(
        failing("Open bill", "id 3f2a9c1e-1111-4222-8333-444455556666 at 2026-12-08T10:00")
    )
    b = parse_run(
        failing("Open bill", "id 9e8d7c6b-1111-4222-8333-444455556666 at 2026-12-09T11:30")
    )
    assert drafts.signature(a) == drafts.signature(b)


@pytest.mark.parametrize("where", ["run", "step"])
def test_a_status_that_is_not_text_is_a_validation_error(where: str) -> None:
    data = json.loads(failed())
    if where == "run":
        data["status"] = []
    else:
        data["steps"][0]["status"] = {}
    with pytest.raises(AgentReportError):
        parse_run(json.dumps(data).encode())


def test_a_corrupt_member_is_a_validation_error() -> None:
    raw = bytearray(bundle({"run/report.json": passed()}))
    start = raw.index(b"run/report.json") + len(b"run/report.json")  # local header's data
    raw[start : start + 40] = b"\xff" * 40
    with pytest.raises(AgentReportError, match="can't be read"):
        parse(bytes(raw))


def test_a_screenshot_named_many_times_is_decompressed_once() -> None:
    data = json.loads(failed())
    for step in data["steps"]:
        step["screenshot"] = "shots/same.png"
    report = json.dumps(data).encode()
    upload = parse(bundle({"a/report.json": report, "a/shots/same.png": png()}))
    shots = list(upload.runs[0].shots.values())
    assert len(shots) == 1 and shots[0] == png()


def test_each_screenshot_is_read_once_across_steps_and_reports(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from testforge.agentrun import report as report_module

    data = json.loads(failed())
    for step in data["steps"]:
        step["screenshot"] = "shots/same.png"
    body = json.dumps(data).encode()
    reads: list[str] = []
    real = report_module._read

    def counting(archive: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int) -> bytes:
        reads.append(info.filename)
        return real(archive, info, limit)

    monkeypatch.setattr(report_module, "_read", counting)
    files = {
        "a/report.json": body,
        "b/report.json": body,
        "a/shots/same.png": png(),
        "b/shots/same.png": png(),
    }
    upload = parse(bundle(files))
    shot_reads = [name for name in reads if name.endswith(".png")]
    assert sorted(shot_reads) == ["a/shots/same.png", "b/shots/same.png"]
    assert all(len(run.shots) == 1 for run in upload.runs)


def test_a_corrupt_lzma_member_is_a_validation_error() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_LZMA) as archive:
        archive.writestr("run/report.json", passed() * 50)
    raw = bytearray(buf.getvalue())
    name_length, extra_length = struct.unpack_from("<HH", raw, 26)
    raw[30 + name_length + extra_length + 4] = 0xFF  # invalid LZMA properties byte
    with pytest.raises(AgentReportError, match="can't be read"):
        parse(bytes(raw))


def test_runtime_counts_in_errors_do_not_split_a_failure() -> None:
    def ambiguous(count: int) -> bytes:
        data = json.loads(failed())
        data["steps"][6].update(
            action="click",
            description='Click "Pay"',
            error=f'"Pay" matches {count} visible elements by button',
        )
        return json.dumps(data).encode()

    assert drafts.signature(parse_run(ambiguous(2))) == drafts.signature(parse_run(ambiguous(3)))


def test_nul_never_reaches_stored_text() -> None:
    data = json.loads(failed())
    data["evidence"]["console_errors"] = ["bad\x00message"]
    data["steps"][6]["error"] = "oops\x00"
    run = parse_run(json.dumps(data).encode())
    assert run.console_errors == ("badmessage",)
    assert run.failed_step is not None and run.failed_step.error == "oops"


def test_folder_names_with_two_dots_are_still_runs() -> None:
    upload = parse(bundle({"run..backup/report.json": passed(), "../evil/report.json": passed()}))
    assert [r.folder for r in upload.runs] == ["run..backup"]


def test_long_logs_are_cut_on_a_character_boundary() -> None:
    from testforge.agent_run_service import _evidence_files
    from testforge.defects import evidence

    data = json.loads(failed())
    data["evidence"]["page_errors"] = ["界" * 500] * 50
    files = dict(_evidence_files(parse_run(json.dumps(data).encode())))
    log = files["page-evidence.log"]
    assert len(log) <= evidence.MAX_LOG_BYTES
    log.decode("utf-8")  # valid UTF-8, so evidence.classify accepts it
    assert evidence.classify("page-evidence.log", log).kind.value == "log"


def test_passes_and_failures_of_a_scenario_share_one_flakiness_identity() -> None:
    import uuid

    from testforge.agent_run_service import _result
    from testforge.flakiness_service import identity
    from testforge.models import TestRun

    run = TestRun(id=uuid.uuid4(), workspace_id=uuid.uuid4())
    bad = parse_run(failed())
    good = parse_run(edited(passed(), scenario=bad.scenario))
    keys = set()
    for agent_run in (bad, good):
        row = _result(agent_run, run, 1)
        keys.add(identity(None, row.external_id, row.browser, row.title, row.location))
    assert len(keys) == 1
