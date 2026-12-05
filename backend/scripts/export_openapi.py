"""Write the API's OpenAPI schema to frontend/openapi.json.

The frontend generates its typed client from this file (`pnpm gen:api`). CI regenerates it and
fails if the committed copy is stale, so API and UI types cannot drift apart.

    uv run python scripts/export_openapi.py
"""

import json
from pathlib import Path

from forge_app.main import create_app
from forge_app.settings import Settings

OUTPUT = Path(__file__).resolve().parents[2] / "frontend" / "openapi.json"


def main() -> None:
    # The schema does not depend on the database; any well-formed URL works.
    app = create_app(Settings(database_url="postgresql+asyncpg://u:p@localhost/x"))
    OUTPUT.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n")
    print(f"wrote {OUTPUT}")


if __name__ == "__main__":
    main()
