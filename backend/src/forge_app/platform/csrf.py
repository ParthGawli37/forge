"""CSRF protection for cookie-authenticated requests.

The session cookie is SameSite=Lax, so browsers already omit it on cross-site POSTs. As a
second layer, every state-changing request must carry a custom header. A cross-site HTML form
cannot set custom headers, and a cross-site fetch() that sets one triggers a CORS preflight,
which this API does not approve. So the header proves the request came from our own frontend.
"""

from starlette.types import ASGIApp, Receive, Scope, Send

from forge_app.platform.errors import error_body

CSRF_HEADER = "x-forge-csrf"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
# The external API authenticates with a bearer token and never reads the session cookie, so a
# forged cross-site request carries no credential there (ADR 0040). The same holds for the MCP
# server (ADR 0041).
# The phone's deliveries are sealed with its own key. The PC's alerts carry a token.
BEARER_ONLY_PREFIXES = ("/api/ext/", "/api/mcp", "/api/v1/phone/", "/api/v1/alerts")


class CsrfHeaderMiddleware:
    def __init__(self, app: ASGIApp, *, path_prefix: str = "/api/") -> None:
        self.app = app
        self.path_prefix = path_prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] not in SAFE_METHODS
            and scope["path"].startswith(self.path_prefix)
            and not scope["path"].startswith(BEARER_ONLY_PREFIXES)
            and CSRF_HEADER.encode() not in dict(scope["headers"])
        ):
            from starlette.responses import JSONResponse

            response = JSONResponse(
                error_body("csrf_failed", f"Missing the {CSRF_HEADER} header."), status_code=403
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)
