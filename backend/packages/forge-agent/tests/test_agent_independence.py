import ast
from pathlib import Path

SRC = Path(__file__).parents[1] / "src" / "forge_agent"
FORBIDDEN = {"forge_core", "testforge", "forge_app", "fastapi", "sqlalchemy"}


def test_the_agent_never_imports_the_backend() -> None:
    """ADR 0035: the agent installs on its own; import-linter checks this too."""
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                assert name.split(".")[0] not in FORBIDDEN, f"{path.name} imports {name}"
