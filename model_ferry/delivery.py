"""Own the ASGI response from upstream selection through the final byte."""

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi.responses import Response
from starlette.datastructures import MutableHeaders
from starlette.types import Message, Receive, Scope, Send

from .stream import encode


class Disconnected(Exception):
    """ASGI 2.4 servers can signal a closed transport directly from send."""


class Output:
    """A single writer. The first response start is the irreversible commit point."""

    def __init__(self, scope: Scope, receive: Receive, send: Send):
        self.scope = scope
        self.receive = receive
        self._send = send
        self.started = False
        self.finished = False

    async def send(self, message: Message) -> None:
        try:
            await self._send(message)
        except OSError as exc:
            raise Disconnected from exc
        if message["type"] == "http.response.body" and not message.get("more_body", False):
            self.finished = True

    async def respond(self, response: Response) -> None:
        self.started = True
        await response(self.scope, self.receive, self.send)

    async def begin_stream(self, headers: dict[str, str]) -> None:
        raw = MutableHeaders(
            headers={
                **headers,
                "Content-Type": "text/event-stream; charset=utf-8",
                "Cache-Control": "no-cache, no-transform",
                "X-Accel-Buffering": "no",
            }
        )
        self.started = True
        await self.send({"type": "http.response.start", "status": 200, "headers": raw.raw})

    async def write(self, data: bytes, *, final: bool = False) -> None:
        await self.send({"type": "http.response.body", "body": data, "more_body": not final})

    async def interrupted(self, code: str) -> None:
        event = {
            "error": {
                "message": "The provider stream was interrupted.",
                "code": code,
                "type": "server_error",
                "param": None,
            }
        }
        await self.write(encode(event), final=True)


class Delivery(Response):
    """Delay HTTP headers until the gateway selects a provider or returns an error."""

    def __init__(self, run: Callable[[Output], Coroutine[Any, Any, None]]):
        super().__init__()
        self.run = run

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # FastAPI has consumed the body. This is the only remaining reader.
        async def disconnect() -> None:
            while (await receive())["type"] != "http.disconnect":
                pass

        output = Output(scope, receive, send)
        worker = asyncio.create_task(self.run(output))
        watcher = asyncio.create_task(disconnect())
        try:
            done, _ = await asyncio.wait((worker, watcher), return_when=asyncio.FIRST_COMPLETED)
            if watcher in done:
                watcher.result()
            # A server may report http.disconnect as soon as the final write succeeds.
            # Let the worker close the upstream response and record the route outcome.
            if worker in done or output.finished:
                await worker
        except Disconnected:
            pass
        finally:
            for task in (worker, watcher):
                if not task.done():
                    task.cancel()
            await asyncio.gather(worker, watcher, return_exceptions=True)
