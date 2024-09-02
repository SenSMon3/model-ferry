"""Own the ASGI response from upstream selection through the final byte."""

from collections.abc import Awaitable, Callable

from fastapi.responses import Response
from starlette.datastructures import MutableHeaders
from starlette.types import Receive, Scope, Send

from .stream import encode


class Output:
    """A single writer. The first response start is the irreversible commit point."""

    def __init__(self, scope: Scope, receive: Receive, send: Send):
        self.scope = scope
        self.receive = receive
        self.send = send
        self.started = False

    async def respond(self, response: Response) -> None:
        self.started = True
        await response(self.scope, self.receive, self.send)

    async def begin_stream(self, headers: dict[str, str]) -> None:
        raw = MutableHeaders(headers={
            **headers,
            "Content-Type": "text/event-stream; charset=utf-8",
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        })
        self.started = True
        await self.send({"type": "http.response.start", "status": 200, "headers": raw.raw})

    async def write(self, data: bytes, *, final: bool = False) -> None:
        await self.send({"type": "http.response.body", "body": data, "more_body": not final})

    async def interrupted(self, code: str) -> None:
        event = {"error": {
            "message": "The provider stream was interrupted.",
            "code": code, "type": "server_error", "param": None,
        }}
        await self.write(encode(event), final=True)


class Delivery(Response):
    """Delay HTTP headers until the gateway selects a provider or returns an error."""

    def __init__(self, run: Callable[[Output], Awaitable[None]]):
        super().__init__()
        self.run = run

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        await self.run(Output(scope, receive, send))
