"""Incremental SSE framing. TCP reads need not align with characters, lines or events."""

import codecs
import re
from collections.abc import AsyncIterable, AsyncIterator

from .upstream import Failure

MAX_EVENT_BYTES = 1024 * 1024
MAX_EVENT_LINES = 4096
_NEWLINE = re.compile(rb"[\r\n]")


async def lines(chunks: AsyncIterable[bytes]) -> AsyncIterator[bytes]:
    line = bytearray()
    after_cr = False
    first = True
    async for chunk in chunks:
        if not chunk:
            continue
        start = int(after_cr and chunk.startswith(b"\n"))
        after_cr = chunk.endswith(b"\r")
        for match in _NEWLINE.finditer(chunk, start):
            end = match.start()
            if end > 0 and chunk[end - 1 : end + 1] == b"\r\n":
                start = end + 1
                continue
            if len(line) + end - start > MAX_EVENT_BYTES:
                raise Failure("event_too_large")
            line.extend(chunk[start:end])
            raw = bytes(line)
            line.clear()
            yield raw.removeprefix(codecs.BOM_UTF8) if first else raw
            first = False
            start = end + 1
        if len(line) + len(chunk) - start > MAX_EVENT_BYTES:
            raise Failure("event_too_large")
        line.extend(chunk[start:])
    # Do not dispatch an event at EOF without its blank terminating line.


async def events(chunks: AsyncIterable[bytes]) -> AsyncIterator[bytes]:
    fields: list[bytes] = []
    size = 0
    async for line in lines(chunks):
        if not line:
            if fields:
                yield b"\n".join(fields)
            fields.clear()
            size = 0
            continue
        field, _, value = line.partition(b":")
        if field == b"data":
            size += len(value) + 1
            if size > MAX_EVENT_BYTES or len(fields) >= MAX_EVENT_LINES:
                raise Failure("event_too_large")
            fields.append(value.removeprefix(b" "))
