"""ALIE stays independent (ADR 0034): no runtime dependencies, no FORGE or framework imports."""

import subprocess
import sys
import tomllib
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]


def test_the_core_declares_no_dependencies():
    project = tomllib.loads((PACKAGE / "pyproject.toml").read_text())["project"]
    assert project["dependencies"] == []


def test_importing_alie_loads_nothing_from_forge_or_frameworks():
    forbidden = [
        "forge_core",
        "forge_app",
        "testforge",
        "selenium",
        "playwright",
        "appium",
        "sqlalchemy",
        "fastapi",
        "pytest",
    ]
    code = (
        "import sys, alie, alie.testing\n"
        f"bad = sorted({{m.split('.')[0] for m in sys.modules}} & set({forbidden!r}))\n"
        "print(','.join(bad))"
    )
    result = subprocess.run(  # noqa: S603  (fixed interpreter and code)
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == ""
