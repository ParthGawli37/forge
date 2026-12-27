"""A cap on request body size, enforced while the body arrives.

FastAPI parses multipart forms (spooling files to disk) before a handler runs, so a handler's
own ``file.read(limit + 1)`` comes too late to stop an oversized upload. This middleware answers
413 as soon as the declared Content-Length, or the bytes actually received, pass the cap.
"""

import re
from collections.abc import Mapping

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from forge_app.platform.errors import error_body

# The largest upload is a 20 MB report; the rest is multipart framing and form fields.
MAX_BODY_BYTES = 21 * 1024 * 1024


class _TooLarge(Exception):
    pass


class BodyLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        max_bytes: int = MAX_BODY_BYTES,
        larger: Mapping[str, int] | None = None,
    ) -> None:
        """``larger``: caps for paths that match a pattern in full."""
        self.app = app
        self.max_bytes = max_bytes
        self.larger = [(re.compile(path), cap) for path, cap in (larger or {}).items()]

    def _cap(self, path: str) -> int:
        return next(
            (cap for pattern, cap in self.larger if pattern.fullmatch(path)), self.max_bytes
        )

    async def _reject(self, scope: Scope, receive: Receive, send: Send, cap: int) -> None:
        from starlette.responses import JSONResponse

        mb = cap // (1024 * 1024)
        response = JSONResponse(
            error_body("too_large", f"The request is larger than {mb} MB."), status_code=413
        )
        await response(scope, receive, send)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cap = self._cap(scope["path"])
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > cap:
            await self._reject(scope, receive, send, cap)
            return
        received = 0
        started = False

        async def counted() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > cap:
                    raise _TooLarge
            return message

        async def tracked(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counted, tracked)
        except _TooLarge:
            if started:  # pragma: no cover - a handler never answers before reading its body
                raise
            await self._reject(scope, receive, send, cap)
