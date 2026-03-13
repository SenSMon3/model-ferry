"""A synthetic pair of Chat Completions routes with controllable stream faults."""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from uuid import uuid4

from fastapi import FastAPI
from fastapi.responses import StreamingResponse

SCENARIOS = ("steady", "slow", "broken", "invalid")
PATH = "/v1/chat/completions"
Record = Callable[[str, str, str], None]


def provider(name: str, scenario: str, record: Record) -> FastAPI:
    if scenario not in SCENARIOS:
        raise ValueError("Unknown fault scenario")
    app = FastAPI()

    @app.post(PATH)
    async def complete(body: dict):
        if body["model"] != name or not body["stream"]:
            raise ValueError("The lab requires streaming and an explicit upstream tag")
        record(name, "open", "Received the request")
        return StreamingResponse(generate(name, scenario, record), media_type="text/event-stream")

    return app


async def generate(name: str, scenario: str, record: Record) -> AsyncIterator[bytes]:
    envelope = {
        "id": f"chatcmpl-{uuid4().hex}",
        "object": "chat.completion.chunk",
        "model": name,
        "created": 0,
    }

    def frame(delta: dict, finish: str | None = None) -> bytes:
        choice = {"index": 0, "delta": delta, "finish_reason": finish}
        return f"data: {json.dumps({**envelope, 'choices': [choice]})}\n\n".encode()

    record(name, "role", "Sent the assistant role")
    yield frame({"role": "assistant", "content": ""})
    if name == "primary" and scenario == "slow":
        try:
            # Keep the TCP socket active without producing any model output.
            for _ in range(50):
                await asyncio.sleep(0.04)
                yield b": heartbeat\n\n"
        finally:
            record(name, "close", "Upstream generator closed")
        return
    await asyncio.sleep(0.025)
    if name == "primary" and scenario == "invalid":
        record(name, "bad", "Sent malformed JSON")
        yield b"data: {broken\n\n"
        return
    for text in ("Pier", " 04" if name == "primary" else " 07", " is open."):
        record(name, "token", text)
        yield frame({"content": text})
        await asyncio.sleep(0.03)
        if name == "primary" and scenario == "broken":
            record(name, "eof", "Closed without [DONE]")
            return
    record(name, "finish", "Sent stop, usage and [DONE]")
    yield frame({}, "stop")
    # Fixed fixture counts exercise usage handling. No tokenizer or model runs here.
    usage = {"prompt_tokens": 5, "completion_tokens": 4, "total_tokens": 9}
    report = {**envelope, "choices": [], "usage": usage}
    yield f"data: {json.dumps(report)}\n\ndata: [DONE]\n\n".encode()
