import json
import zipfile
from pathlib import Path

import pytest

from forge_agent.cli import main


def _run_folder(root: Path, name: str, shots: list[str]) -> Path:
    folder = root / name
    (folder / "shots").mkdir(parents=True)
    steps = [{"index": i, "screenshot": s} for i, s in enumerate(shots, 1)]
    (folder / "report.json").write_text(json.dumps({"scenario": name, "steps": steps}))
    for shot in shots:
        if not shot.startswith(".."):
            (folder / shot).write_bytes(b"png")
    (folder / "report.html").write_text("<html>")
    (folder / "shots" / "stray.png").write_bytes(b"png")
    return folder


def test_pack_zips_reports_and_named_screenshots_only(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = tmp_path / "runs"
    _run_folder(runs, "login", ["shots/01-open.png"])
    _run_folder(runs, "bills", ["shots/01-open.png", "../outside.png"])
    (tmp_path / "outside.png").write_bytes(b"secret")
    target = tmp_path / "out.zip"

    assert main(["pack", str(runs), "-o", str(target)]) == 0

    assert "Packed 2 run(s)" in capsys.readouterr().out
    with zipfile.ZipFile(target) as archive:
        assert sorted(archive.namelist()) == [
            "bills/report.json",
            "bills/shots/01-open.png",
            "login/report.json",
            "login/shots/01-open.png",
        ]


def test_pack_a_single_run_folder_and_same_names(tmp_path: Path) -> None:
    one = _run_folder(tmp_path / "a", "run", [])
    two = _run_folder(tmp_path / "b", "run", [])
    target = tmp_path / "out.zip"
    assert main(["pack", str(one), str(two), "-o", str(target)]) == 0
    with zipfile.ZipFile(target) as archive:
        assert sorted(archive.namelist()) == ["run-2/report.json", "run/report.json"]


def test_pack_without_runs_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["pack", str(tmp_path), "-o", str(tmp_path / "x.zip")]) == 2
    assert "no run folders" in capsys.readouterr().err
