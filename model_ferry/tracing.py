"""Issue server-side IDs so arbitrary caller input never becomes a log field."""

import json
import logging
import time
from dataclasses import dataclass, field
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

LOG = logging.getLogger("model_ferry.attempt")
TOKEN_KEYS = ("prompt_tokens", "completion_tokens", "total_tokens")


@dataclass
class Attempt:
    request_id: str
    number: int
    stream: bool
    started: float = field(default_factory=time.monotonic)
    outcome: str = "cancelled"
    cleanup_error: str | None = None
    first_output_ms: float | None = None
    tokens: dict[str, int] = field(default_factory=dict)

    def elapsed(self) -> float:
        return round((time.monotonic() - self.started) * 1000, 2)

    def usage(self, raw: object) -> None:
        if not isinstance(raw, dict):
            return
        for key in TOKEN_KEYS:
            value = raw.get(key)
            if type(value) is int and 0 <= value < 2**63:
                self.tokens[key] = value

    def record(self, name: str) -> None:
        # No free-form provider strings, request headers, messages or exception text.
        LOG.info(
            json.dumps(
                {
                    "request_id": self.request_id,
                    "attempt": self.number,
                    "route": name,
                    "stream": self.stream,
                    "outcome": self.outcome,
                    "cleanup_error": self.cleanup_error,
                    "elapsed_ms": self.elapsed(),
                    "first_output_ms": self.first_output_ms,
                    "usage": self.tokens or None,
                },
                separators=(",", ":"),
            )
        )


class RequestID:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request_id = uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id

        async def identified(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        await self.app(scope, receive, identified)
