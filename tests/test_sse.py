import asyncio

import pytest

from model_ferry.sse import events
from model_ferry.upstream import Failure


def parse(*pieces):
    async def source():
        for piece in pieces:
            yield piece

    async def collect():
        return [event async for event in events(source())]

    return asyncio.run(collect())


@pytest.mark.parametrize("separator", [b"\n", b"\r", b"\r\n"])
def test_every_split_of_a_multiline_unicode_event(separator):
    wire = separator.join(
        [
            b"\xef\xbb\xbf: keep-alive",
            b"event: message",
            b"id: 42",
            b'data: {"token":',
            'data: "🌊"}'.encode(),
            b"",
            b"data:[DONE]",
            b"",
            b"",
        ]
    )
    expected = ['{"token":\n"🌊"}'.encode(), b"[DONE]"]
    assert parse(*(bytes([b]) for b in wire)) == expected
    for position in range(len(wire) + 1):
        assert parse(wire[:position], b"", wire[position:]) == expected


def test_comments_and_incomplete_final_record_do_not_dispatch():
    assert parse(b":ping\n\ndata:  leading space\n\ndata: [DONE]\n") == [b" leading space"]


@pytest.mark.parametrize(
    "wire",
    [
        b"12345678901234567",
        b"data: 123456789\n" * 2,
        b"data: 12345678901234567\n",
    ],
)
def test_limits_apply_to_unterminated_lines_and_multiline_events(monkeypatch, wire):
    monkeypatch.setattr("model_ferry.sse.MAX_EVENT_BYTES", 16)
    with pytest.raises(Failure, match="event_too_large"):
        parse(wire)
