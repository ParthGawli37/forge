import functools
import os
import threading
from collections.abc import Iterator
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SITE = Path(__file__).parent / "site"
EXAMPLES = Path(__file__).parents[1] / "examples" / "society-billing"
# chromium (bundled, installed in CI) by default; set FORGE_AGENT_TEST_BROWSER=chrome to use the
# installed Google Chrome instead.
BROWSER = os.environ.get("FORGE_AGENT_TEST_BROWSER", "chromium")


class _Quiet(SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="session")
def site_url() -> Iterator[str]:
    """Serves the test pages and the society billing demo from one loopback server."""
    root = SITE.parent.parent
    handler = functools.partial(_Quiet, directory=str(root))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(scope="session")
def browser_available() -> str:
    """The browser tests need a real browser. Locally they are skipped when none is installed;
    CI sets FORGE_AGENT_REQUIRE_BROWSER=1 so a missing browser fails instead of skipping."""
    from forge_agent.browser import BrowserDriver

    try:
        BrowserDriver(BROWSER, headless=True).close()  # type: ignore[arg-type]
    except Exception as exc:
        if os.environ.get("FORGE_AGENT_REQUIRE_BROWSER") == "1":
            raise
        pytest.skip(f"no {BROWSER} browser here: {str(exc).splitlines()[0]}")
    return BROWSER
