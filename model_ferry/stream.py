"""Delay provider selection until a choice carries output or explicitly finishes."""

import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

import httpx

from .sse import events
from .upstream import Failure, check_message, parse_object

DONE = b"data: [DONE]\n\n"
MAX_PRELUDE_BYTES = 128 * 1024
MAX_PRELUDE_EVENTS = 32


def encode(data: dict) -> bytes:
    return (
        b"data: " + json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode() + b"\n\n"
    )


def has_output(data: dict) -> bool:
    choices = data.get("choices")
    if not isinstance(choices, list) or (not choices and not isinstance(data.get("usage"), dict)):
        raise Failure("invalid_response")
    selected = False
    for choice in choices:
        if not isinstance(choice, dict) or not isinstance(choice.get("delta"), dict):
            raise Failure("invalid_response")
        delta = choice["delta"]
        finish = choice.get("finish_reason")
        if finish is not None and not isinstance(finish, str):
            raise Failure("invalid_response")
        check_message(delta, partial=True)
        # Conservatively commit nonempty provider extensions, including tool arguments.
        if finish or any(value for key, value in delta.items() if key != "role"):
            selected = True
    return selected


@dataclass(frozen=True)
class Packet:
    wire: bytes
    output: bool = False
    usage: dict | None = None


async def packets(
    response: httpx.Response, alias: str, *, check_deadline: Callable[[], None] | None = None
) -> AsyncIterator[Packet]:
    mime = response.headers.get("content-type", "").split(";")[0].strip().lower()
    if mime != "text/event-stream":
        raise Failure("invalid_stream")

    async def chunks() -> AsyncIterator[bytes]:
        # SSE comments never become packets. Check each read, even for keep-alives.
        async for chunk in response.aiter_bytes():
            if check_deadline is not None:
                check_deadline()
            yield chunk

    stream_id = None
    async for raw in events(chunks()):
        if raw.strip() == b"[DONE]":
            yield Packet(DONE)
            return
        data = parse_object(raw)
        if stream_id is None:
            stream_id = data.get("id")
        if data.get("id", stream_id) != stream_id:
            raise Failure("stream_id_changed")
        data["model"] = alias
        yield Packet(encode(data), has_output(data), data.get("usage"))
    raise Failure("truncated_stream")


async def prelude(source: AsyncIterator[Packet]) -> list[Packet]:
    buffered: list[Packet] = []
    size = 0
    async for packet in source:
        if packet.wire == DONE:
            raise Failure("empty_stream")
        buffered.append(packet)
        if packet.output:
            return buffered
        size += len(packet.wire)
        if len(buffered) > MAX_PRELUDE_EVENTS or size > MAX_PRELUDE_BYTES:
            raise Failure("prelude_too_large")
    raise Failure("truncated_stream")
