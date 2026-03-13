import asyncio

import httpx
import pytest

from model_ferry.stream import DONE, encode, has_output, packets, prelude
from model_ferry.upstream import Failure


def chunk(delta, finish=None, stream_id="id"):
    return encode(
        {
            "id": stream_id,
            "object": "chat.completion.chunk",
            "created": 0,
            "model": "upstream",
            "choices": [{"delta": delta, "index": 0, "finish_reason": finish}],
        }
    )


ROLE = chunk({"role": "assistant", "content": ""})
TEXT = chunk({"content": "A"})
STOP = chunk({}, "stop")
USAGE = encode({"id": "id", "choices": [], "usage": {"total_tokens": 5}})


def stream(*pieces):
    return httpx.Response(
        200, content=b"".join(pieces), headers={"content-type": "text/event-stream; charset=utf-8"}
    )


def read(*pieces):
    async def run():
        source = packets(stream(*pieces), "local-chat")
        prefix = await prelude(source)
        return prefix, [item async for item in source]

    return asyncio.run(run())


@pytest.mark.parametrize(
    "first",
    [
        TEXT,
        STOP,
        chunk({"content": " "}),
        chunk({"refusal": "no"}),
        chunk({"tool_calls": [{"index": 0, "function": {"name": "lookup"}}]}),
        chunk({"reasoning_content": "thinking"}),
    ],
)
def test_prelude_selects_first_output_including_tool_calls_and_empty_finishes(first):
    prefix, rest = read(ROLE, first, USAGE, DONE)
    assert len(prefix) == 2
    assert b"local-chat" in prefix[0].wire and b"upstream" not in prefix[0].wire
    assert rest[0].usage == {"total_tokens": 5}
    assert rest[-1].wire == DONE


@pytest.mark.parametrize(
    ("wire", "reason"),
    [
        (ROLE + DONE, "empty_stream"),
        (ROLE * 33, "prelude_too_large"),
        (TEXT + STOP, "truncated_stream"),
        (TEXT + chunk({}, "stop", "other"), "stream_id_changed"),
        (chunk({"content": 3}), "invalid_response"),
    ],
)
def test_invalid_streams(wire, reason):
    with pytest.raises(Failure, match=reason):
        read(wire)


def test_role_and_empty_arrays_are_not_first_output():
    assert not has_output({"choices": [{"delta": {"role": "assistant", "tool_calls": []}}]})
