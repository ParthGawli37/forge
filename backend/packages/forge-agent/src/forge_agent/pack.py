"""Pack run folders into one ZIP for FORGE's "Import agent runs" (QA2).

Only each run's ``report.json`` and the screenshots its steps name go in, so HTML reports,
stray files and anything outside the run folder are left out. A folder is a run folder when it
holds ``report.json``; otherwise its direct sub-folders that do are packed.
"""

from __future__ import annotations

import json
import posixpath
import zipfile
from pathlib import Path

REPORT = "report.json"


class PackError(ValueError):
    pass


def run_folders(paths: list[Path]) -> list[Path]:
    found: list[Path] = []
    for path in paths:
        if (path / REPORT).is_file():
            found.append(path)
        elif path.is_dir():
            found += sorted(p for p in path.iterdir() if (p / REPORT).is_file())
        else:
            raise PackError(f"{path} is not a folder")
    if not found:
        raise PackError("no run folders (folders with report.json) found")
    return found


def _shots(folder: Path, report: dict[str, object]) -> list[str]:
    names = []
    steps = report.get("steps")
    for step in steps if isinstance(steps, list) else []:
        shot = step.get("screenshot") if isinstance(step, dict) else None
        if not isinstance(shot, str) or not shot:
            continue
        norm = posixpath.normpath(shot)
        if norm.startswith(("..", "/")) or "\\" in shot:
            continue
        if (folder / norm).is_file():
            names.append(norm)
    return names


def pack(paths: list[Path], target: Path) -> int:
    """Write ``target`` and return how many runs it holds."""
    folders = run_folders(paths)
    used: set[str] = set()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for folder in folders:
            name = folder.resolve().name or "run"
            prefix, n = name, 2
            while prefix in used:
                prefix, n = f"{name}-{n}", n + 1
            used.add(prefix)
            raw = (folder / REPORT).read_bytes()
            try:
                report = json.loads(raw)
            except json.JSONDecodeError:
                raise PackError(f"{folder / REPORT} is not valid JSON") from None
            if not isinstance(report, dict):
                raise PackError(f"{folder / REPORT} is not a forge-agent report")
            archive.writestr(f"{prefix}/{REPORT}", raw)
            for shot in _shots(folder, report):
                archive.write(folder / shot, f"{prefix}/{shot}")
    return len(folders)
