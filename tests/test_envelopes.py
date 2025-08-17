"""Validate provider fields on the correct side of the output commit point."""

import json

import httpx
import pytest
from test_chat import BACKUP, BODY, COMPLETION, PATH, PRIMARY, gateway
from test_stream import DONE, ROLE, STOP, TEXT, chunk, stream


@pytest.mark.parametrize(
    "message",
    [
        {"content": False},
        {"content": 42},
        {"content": {"text": "private"}},
        {"content": None},
        {"role": False, "content": "private"},
        {"refusal": []},
        {"tool_calls": False},
        {"tool_calls": []},
        {"tool_calls": [None]},
        {"tool_calls": [{"function": {"name": "lookup", "arguments": {}}}]},
        {"function_call": "private"},
    ],
)
def test_invalid_json_message_fails_over_before_returning_a_result(message):
    def provider(request):
        if request.url.host == "a":
            return httpx.Response(200, json={"choices": [{"message": message}]})
        return httpx.Response(200, json=COMPLETION)

    with gateway(provider, PRIMARY, BACKUP) as client:
        reply = client.post(PATH, json=BODY)
        assert reply.status_code == 200
        assert reply.headers["x-ferry-route"] == "backup"
        assert reply.headers["x-ferry-attempts"] == "2"
        assert reply.json()["choices"] == COMPLETION["choices"]


@pytest.mark.parametrize(
    ("message", "finish"),
    [
        (
            {
                "content": None,
                "tool_calls": [
                    {"id": "a", "type": "function", "function": {"name": "find", "arguments": "{}"}}
                ],
            },
            "tool_calls",
        ),
        ({"tool_calls": [{"type": "custom", "custom": {"name": "run", "input": "a"}}]}, "stop"),
        ({"function_call": {"name": "find", "arguments": "{}"}}, "function_call"),
        ({"content": None, "refusal": "Declined"}, "stop"),
        ({"content": None}, "content_filter"),
        ({"content": "", "tool_calls": []}, "stop"),
    ],
)
def test_legitimate_empty_text_responses_remain_valid(message, finish):
    choices = [{"message": {"role": "assistant", **message}, "finish_reason": finish}]
    with gateway(lambda _: httpx.Response(200, json={"choices": choices})) as client:
        reply = client.post(PATH, json=BODY)
        assert reply.json()["choices"] == choices


@pytest.mark.parametrize(
    "bad",
    [
        {"role": False},
        {"tool_calls": [None]},
        {"tool_calls": ["private"]},
        {"tool_calls": [{"index": True}]},
        {"tool_calls": [{"index": 0, "function": {"arguments": 12}}]},
        {"function_call": ["private"]},
    ],
)
@pytest.mark.parametrize("committed", [False, True])
def test_invalid_delta_respects_the_stream_boundary(bad, committed):
    def provider(request):
        if request.url.host == "a":
            return stream(TEXT if committed else ROLE, chunk(bad), DONE)
        return stream(TEXT, STOP, DONE)

    with gateway(provider, PRIMARY, BACKUP) as client:
        reply = client.post(PATH, json={**BODY, "stream": True})
        assert reply.headers["x-ferry-route"] == ("primary" if committed else "backup")
        assert reply.headers["x-ferry-attempts"] == ("1" if committed else "2")
        assert (b"invalid_response" in reply.content) == committed
        assert (DONE in reply.content) != committed
        assert b"private" not in reply.content


def test_split_tool_arguments_commit_once_without_requiring_complete_json_in_a_delta():
    parts = [
        {"index": 0, "id": "tool-1", "type": "function", "function": {"name": "find"}},
        {"index": 0, "function": {"arguments": '{"city":'}},
        {"index": 0, "function": {"arguments": '"Paris"}'}},
    ]
    frames = [chunk({"content": None, "tool_calls": [part]}) for part in parts]
    with gateway(lambda _: stream(ROLE, *frames, chunk({}, "tool_calls"), DONE)) as client:
        reply = client.post(PATH, json={**BODY, "stream": True})
        assert reply.content.endswith(DONE)
        events = [
            json.loads(line[6:])
            for line in reply.content.splitlines()
            if line.startswith(b"data: {")
        ]
        deltas = [event["choices"][0]["delta"] for event in events]
        assert deltas[0]["role"] == "assistant"
        assert [delta["tool_calls"][0] for delta in deltas[1:-1]] == parts
