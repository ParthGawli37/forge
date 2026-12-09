"""``forge-agent suite``: run Java and Python suites and pack their results (QA5)."""

from __future__ import annotations

import os
import shutil
import sys
import time
import zipfile
from pathlib import Path

import pytest

from forge_agent import cli, suites
from forge_agent.suites import SuiteError, pack_results, plan, run_suite

JUNIT = b'<testsuite name="A"><testcase classname="A" name="t"/></testsuite>'


def _old(path: Path) -> None:
    stamp = time.time() - 3600
    os.utime(path, (stamp, stamp))


def test_arguments_replace_the_default_goal(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(suites.shutil, "which", lambda name: f"/bin/{name}")
    assert plan("maven", tmp_path, tmp_path, []).argv == ["/bin/mvn", "-B", "test"]
    assert plan("maven", tmp_path, tmp_path, ["test", "-Dtest=LoginTest"]).argv == [
        "/bin/mvn",
        "-B",
        "test",
        "-Dtest=LoginTest",
    ]
    assert plan("maven", tmp_path, tmp_path, ["verify"]).argv == ["/bin/mvn", "-B", "verify"]
    wrapper = tmp_path / ("mvnw.cmd" if os.name == "nt" else "mvnw")
    wrapper.write_text("")
    assert plan("maven", tmp_path, tmp_path, []).argv[0] == str(wrapper.resolve())


def test_gradle_prefers_the_wrapper(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(suites.shutil, "which", lambda name: f"/bin/{name}")
    assert plan("gradle", tmp_path, tmp_path, []).argv == ["/bin/gradle", "test"]
    wrapper = tmp_path / ("gradlew.bat" if os.name == "nt" else "gradlew")
    wrapper.write_text("")
    assert plan("gradle", tmp_path, tmp_path, ["test", "--tests", "*Login*"]).argv == [
        str(wrapper.resolve()),
        "test",
        "--tests",
        "*Login*",
    ]


def test_robot_writes_only_output_xml(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(suites.shutil, "which", lambda name: f"/bin/{name}")
    argv = plan("robot", tmp_path, tmp_path / "out", ["--include", "smoke", "tests"]).argv
    assert argv[-3:] == ["--include", "smoke", "tests"]
    argv = plan("robot", tmp_path, tmp_path / "out", []).argv
    assert argv[-1] == "." and "--log" in argv and argv[argv.index("--log") + 1] == "NONE"


def test_a_missing_tool_is_named(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(suites.shutil, "which", lambda name: None)
    with pytest.raises(SuiteError, match="mvn isn't installed"):
        plan("maven", tmp_path, tmp_path, [])


def test_only_fresh_result_files_are_packed(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(suites.shutil, "which", lambda name: f"/bin/{name}")
    reports = tmp_path / "core" / "target" / "surefire-reports"
    reports.mkdir(parents=True)
    stale = reports / "TEST-Old.xml"
    stale.write_bytes(JUNIT)
    _old(stale)
    (reports / "notes.txt").write_text("x")
    hidden = tmp_path / "node_modules" / "x" / "target" / "surefire-reports"
    hidden.mkdir(parents=True)
    seen: list[list[str]] = []

    def fake(argv: list[str], cwd: Path) -> int:
        seen.append(argv)
        (reports / "TEST-com.shop.LoginTest.xml").write_bytes(JUNIT)
        (hidden / "TEST-Vendor.xml").write_bytes(JUNIT)
        return 1

    result = run_suite("maven", tmp_path, tmp_path / "out", [], runner=fake)
    assert result.exit_code == 1 and seen[0][-1] == "test"
    assert [p.name for p in result.files] == ["TEST-com.shop.LoginTest.xml"]
    target = tmp_path / "results.zip"
    assert pack_results(result, tmp_path, target) == 1
    with zipfile.ZipFile(target) as archive:
        assert archive.namelist() == ["core/target/surefire-reports/TEST-com.shop.LoginTest.xml"]


def test_oversized_result_files_are_left_out(tmp_path: Path) -> None:
    big = tmp_path / "TEST-Big.xml"
    with big.open("wb") as handle:
        handle.truncate(suites.MAX_FILE + 1)
    result = suites.SuiteResult(exit_code=0, files=[big])
    assert pack_results(result, tmp_path, tmp_path / "r.zip") == 0
    assert result.skipped == ["TEST-Big.xml is larger than 20 MB"]


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "shop"
    (project / "tests").mkdir(parents=True)
    (project / "tests" / "test_cart.py").write_text(
        "def test_adds():\n    assert 1 + 1 == 2\n\n"
        "def test_total():\n    assert 'Total: 90' == 'Total: 100'\n"
    )
    return project


@pytest.mark.skipif(shutil.which("pytest") is None, reason="pytest is not on PATH")
def test_a_real_pytest_run_through_the_cli(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    project = _project(tmp_path)
    out = tmp_path / "report"
    code = cli.main(
        [
            "suite",
            "pytest",
            "--dir",
            str(project),
            "--out",
            str(out),
            "--",
            "-q",
            "-p",
            "no:cacheprovider",
        ]
    )
    printed = capsys.readouterr().out
    assert code == 1 and "pytest exited with 1. Packed 1 result file(s)" in printed
    with zipfile.ZipFile(out / "forge-results.zip") as archive:
        [name] = archive.namelist()
        xml = archive.read(name).decode()
    assert 'name="test_total"' in xml and "<failure" in xml


def test_no_results_is_an_error(tmp_path: Path, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(suites.shutil, "which", lambda name: sys.executable)
    monkeypatch.setattr(suites, "_run", lambda argv, cwd: 1)
    code = cli.main(["suite", "maven", "--dir", str(tmp_path), "--out", str(tmp_path / "o")])
    assert code == 2 and "wrote no result files" in capsys.readouterr().err
    assert cli.main(["suite", "maven", "--dir", str(tmp_path / "nope")]) == 2


def test_a_recent_report_from_an_earlier_build_is_not_packed(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(suites.shutil, "which", lambda name: f"/bin/{name}")
    reports = tmp_path / "target" / "surefire-reports"
    reports.mkdir(parents=True)
    (reports / "TEST-Old.xml").write_bytes(JUNIT)  # written a moment ago, not by this run
    rerun = reports / "TEST-Rerun.xml"
    rerun.write_bytes(JUNIT)

    def fake(argv: list[str], cwd: Path) -> int:
        (reports / "TEST-New.xml").write_bytes(JUNIT)
        rerun.write_bytes(JUNIT + b" ")  # rewritten by this run
        return 0

    result = run_suite("maven", tmp_path, tmp_path / "out", [], runner=fake)
    assert [p.name for p in result.files] == ["TEST-New.xml", "TEST-Rerun.xml"]


def test_a_package_forge_would_refuse_is_an_error(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(suites, "MAX_UNPACKED", 100)
    files = []
    for n in range(3):
        path = tmp_path / f"TEST-{n}.xml"
        path.write_bytes(JUNIT)  # 67 bytes each
        files.append(path)
    with pytest.raises(SuiteError, match="more than 100 MB"):
        pack_results(suites.SuiteResult(exit_code=0, files=files), tmp_path, tmp_path / "r.zip")
    monkeypatch.setattr(suites, "MAX_UNPACKED", 10_000)
    monkeypatch.setattr(suites, "MAX_UPLOAD", 10)
    with pytest.raises(SuiteError, match="over 20 MB"):
        pack_results(suites.SuiteResult(exit_code=0, files=files), tmp_path, tmp_path / "r.zip")
    assert not (tmp_path / "r.zip").exists()


def test_agent_options_before_the_tool_arguments(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    seen: list[list[str]] = []

    def fake_run(tool: str, project: Path, out: Path, extra: list[str]) -> suites.SuiteResult:
        seen.append([tool, str(project), *extra])
        return suites.SuiteResult(exit_code=0)

    monkeypatch.setattr(cli, "run_suite", fake_run)
    cli.main(["suite", "pytest", "--dir", "shop", "--out", str(tmp_path / "o"), "--", "-q", "--x"])
    cli.main(["suite", "robot", "--out", str(tmp_path / "p")])
    assert seen == [["pytest", "shop", "-q", "--x"], ["robot", "."]]
