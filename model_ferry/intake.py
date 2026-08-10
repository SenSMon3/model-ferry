"""Limit request bytes as FastAPI reads them, including chunked transfers."""

from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_REQUEST_BYTES = 2 * 1024 * 1024


class TooLarge(HTTPException):
    def __init__(self):
        super().__init__(413)


class BodyLimit:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        remaining = MAX_REQUEST_BYTES

        async def limited() -> Message:
            nonlocal remaining
            message = await receive()
            if message["type"] == "http.request":
                remaining -= len(message.get("body", b""))
                if remaining < 0:
                    raise TooLarge()
            return message

        await self.app(scope, limited, send)
