from pathlib import Path

import pytest

from forge_agent.cli import main

EXAMPLES = Path(__file__).parents[1] / "examples" / "society-billing"


def test_check_lists_the_steps(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check", str(EXAMPLES / "owner-bills.forge")]) == 0
    out = capsys.readouterr().out
    assert "OK: 'Owner sees the family's bills' has 8 steps" in out
    assert "••••••" in out


def test_a_bad_scenario_exits_2_with_the_line(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bad = tmp_path / "bad.forge"
    bad.write_text('open https://a.test\nclik "Go"\n')
    assert main(["check", str(bad)]) == 2
    assert "line 2" in capsys.readouterr().err


def test_a_missing_file_exits_2(tmp_path: Path) -> None:
    assert main(["check", str(tmp_path / "nope.forge")]) == 2


def test_explore_refuses_non_web_addresses(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["explore", "file:///etc/passwd"]) == 2


def test_default_report_folders_are_unique(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from forge_agent.cli import _out_dir

    monkeypatch.chdir(tmp_path)
    first, second = _out_dir(None, "run"), _out_dir(None, "run")
    assert first != second and first.is_dir() and second.is_dir()


def test_explore_report_replaces_old_scenarios(tmp_path: Path) -> None:
    from forge_agent.explore import snapshot_from_dict
    from forge_agent.report import write_explore_report

    (tmp_path / "scenarios").mkdir()
    (tmp_path / "scenarios" / "07.forge").write_text("old")
    snap = snapshot_from_dict("https://x.test", {"title": "x", "headings": [], "elements": []})
    write_explore_report(snap, [], tmp_path)
    assert list((tmp_path / "scenarios").glob("*.forge")) == []
