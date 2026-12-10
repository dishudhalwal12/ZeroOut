"""Request-size guard middleware (rejects oversized bodies with 413)."""

from collections.abc import Awaitable, Callable

from fastapi.responses import JSONResponse
from starlette.types import Receive, Scope, Send

MAX_REQUEST_BODY_BYTES = 1_048_576


class RequestSizeLimitMiddleware:
    """Reject requests whose declared Content-Length exceeds 1 MB (413).

    Lightweight DoS guard: inspects the header only (no body buffering);
    chunked requests without Content-Length are unaffected.
    """

    def __init__(self, app: Callable[[Scope, Receive, Send], Awaitable[None]]) -> None:
        """Wrap the ASGI app."""
        self.app = app

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        """Pass through unless the declared body size exceeds the cap."""
        if scope.get("type") == "http":
            for name, value in scope.get("headers", []):
                if name.lower() == b"content-length":
                    try:
                        size = int(value)
                    except ValueError:
                        break
                    if size > MAX_REQUEST_BODY_BYTES:
                        response = JSONResponse(
                            status_code=413,
                            content={"detail": "Request body too large"},
                        )
                        await response(scope, receive, send)
                        return
                    break
        await self.app(scope, receive, send)


