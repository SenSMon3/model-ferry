import asyncio
import json

import httpx
import pytest
from test_chat import BACKUP, BODY, PATH, PRIMARY, gateway
from test_stream import DONE, ROLE, STOP, TEXT, USAGE, stream

ASK = {**BODY, "stream": True, "stream_options": {"include_usage": True}}


class Delayed(httpx.AsyncByteStream):
    def __init__(self, prefix):
        self.prefix = prefix
        self.closed = False

    async def __aiter__(self):
        yield self.prefix
        await asyncio.sleep(5)
        yield DONE

    async def aclose(self):
        self.closed = True


def delayed(source):
    return httpx.Response(200, stream=source, headers={"content-type": "text/event-stream"})


def test_stream_preserves_usage_terminal_and_logical_model():
    def provider(request):
        assert request.headers["accept"] == "text/event-stream"
        assert json.loads(request.content)["stream_options"]["include_usage"] is True
        return stream(ROLE, TEXT, STOP, USAGE, DONE)

    with gateway(provider) as client:
        reply = client.post(PATH, json=ASK)
        assert reply.headers["content-type"].startswith("text/event-stream")
        assert reply.content.endswith(DONE)
        assert b"upstream" not in reply.content
        assert reply.content.count(b"local-chat") == 4
        assert b'"total_tokens":5' in reply.content


def test_first_output_timeout_discards_primary_metadata_and_closes_its_socket():
    source = Delayed(ROLE)
    route = PRIMARY.model_copy(update={"first_token_s": 0.03})

    def provider(request):
        if request.url.host == "a":
            return delayed(source)
        assert source.closed
        return stream(TEXT, STOP, DONE)

    with gateway(provider, route, BACKUP) as client:
        reply = client.post(PATH, json=ASK)
        assert reply.headers["x-ferry-route"] == "backup"
        assert b"assistant" not in reply.content
        assert reply.content.endswith(DONE)


@pytest.mark.parametrize("bad", [b"data: {broken}\n\n", b"data: \xff\n\n", b""])
def test_corruption_after_output_never_splices_providers_or_invents_done(bad):
    def provider(request):
        assert request.url.host == "a"
        return stream(TEXT, bad)

    with gateway(provider, PRIMARY, BACKUP) as client:
        reply = client.post(PATH, json=ASK)
        assert reply.status_code == 200
        assert reply.headers["x-ferry-attempts"] == "1"
        assert b'"content":"A"' in reply.content
        assert b'"error":' in reply.content
        assert DONE not in reply.content
        assert b"broken" not in reply.content


def test_malformed_stream_can_still_report_http_error_before_output():
    with gateway(lambda _: stream(ROLE, b"data: garbage\n\n")) as client:
        reply = client.post(PATH, json=ASK)
        assert reply.status_code == 502
        assert reply.json()["error"]["code"] == "invalid_response"


def test_idle_timeout_after_output_does_not_retry():
    source = Delayed(TEXT)
    route = PRIMARY.model_copy(update={"idle_s": 0.03})
    with gateway(lambda _: delayed(source), route, BACKUP) as client:
        reply = client.post(PATH, json=ASK)
        assert reply.headers["x-ferry-route"] == "primary"
        assert b"upstream_timeout" in reply.content
        assert DONE not in reply.content
        assert source.closed


class Buffered(httpx.AsyncByteStream):
    """Advance this event loop's clock without yielding control to its timer callbacks."""

    def __init__(self, *frames):
        self.frames = frames
        self.clock = pytest.MonkeyPatch()
        self.read = 0
        self.closed = False

    async def __aiter__(self):
        loop = asyncio.get_running_loop()
        self.now = loop.time()
        self.clock.setattr(loop, "time", lambda: self.now)
        for delay, data in self.frames:
            self.now += delay
            self.read += 1
            yield data

    async def aclose(self):
        self.clock.undo()
        self.closed = True


@pytest.mark.parametrize("noise", [ROLE, USAGE, b": keep-alive\n\n"], ids=["role", "usage", "ping"])
def test_role_noise_does_not_keep_an_idle_stream_open(noise):
    # Each gap fits the budget, but the second noise frame arrives after it.
    source = Buffered((0, TEXT), (3, noise), (3, noise), (0, DONE))
    route = PRIMARY.model_copy(update={"idle_s": 5})
    with gateway(lambda _: delayed(source), route, BACKUP) as client:
        reply = client.post(PATH, json=ASK)
        assert reply.headers["x-ferry-attempts"] == "1"
        assert b'"content":"A"' in reply.content
        assert b"upstream_timeout" in reply.content
        assert DONE not in reply.content
        assert source.read == 3
        assert source.closed


@pytest.mark.parametrize("last", [TEXT, DONE], ids=["output", "done"])
def test_buffered_data_at_the_deadline_cannot_revive_a_stream(last):
    source = Buffered((0, TEXT), (5, last), (0, DONE))
    route = PRIMARY.model_copy(update={"idle_s": 5})
    with gateway(lambda _: delayed(source), route, BACKUP) as client:
        reply = client.post(PATH, json=ASK)
        assert reply.content.count(b'"content":"A"') == 1
        assert b"upstream_timeout" in reply.content
        assert DONE not in reply.content
        assert source.closed


def test_actual_output_renews_the_idle_budget():
    source = Buffered((0, TEXT), (3, TEXT), (3, DONE))
    route = PRIMARY.model_copy(update={"idle_s": 5})
    with gateway(lambda _: delayed(source), route) as client:
        reply = client.post(PATH, json=ASK)
        assert reply.content.count(b'"content":"A"') == 2
        assert reply.content.endswith(DONE)
        assert source.closed


def test_buffered_packet_cannot_cross_the_deadline_during_decoding(monkeypatch):
    from model_ferry import stream as parser

    source = Buffered((0, TEXT + STOP + DONE))
    original = parser.parse_object

    def decode(raw):
        data = original(raw)
        if data["choices"][0]["finish_reason"]:
            source.now += 6
        return data

    monkeypatch.setattr(parser, "parse_object", decode)
    route = PRIMARY.model_copy(update={"idle_s": 5})
    with gateway(lambda _: delayed(source), route) as client:
        reply = client.post(PATH, json=ASK)
        assert b'"content":"A"' in reply.content
        assert b"upstream_timeout" in reply.content
        assert b'"stop"' not in reply.content and DONE not in reply.content
        assert source.closed


def test_sending_metadata_to_a_slow_client_does_not_charge_the_idle_budget(monkeypatch):
    from model_ferry.delivery import Output

    source = Buffered((0, TEXT), (2, ROLE), (2, DONE))
    original = Output.write

    async def write(self, data, *, final=False):
        if b'"role":"assistant"' in data:
            source.now += 10
        await original(self, data, final=final)

    monkeypatch.setattr(Output, "write", write)
    route = PRIMARY.model_copy(update={"idle_s": 5})
    with gateway(lambda _: delayed(source), route) as client:
        reply = client.post(PATH, json=ASK)
        assert b'"role":"assistant"' in reply.content
        assert reply.content.endswith(DONE)
        assert source.closed


def advance_past_budget(monkeypatch):
    loop = asyncio.get_running_loop()
    clock = loop.time
    monkeypatch.setattr(loop, "time", lambda: clock() + 6)


@pytest.mark.parametrize("backup", [False, True])
def test_buffered_json_past_the_response_budget_is_never_published(monkeypatch, caplog, backup):
    from model_ferry.tracing import LOG

    class LateBody(Delayed):
        async def __aiter__(self):
            advance_past_budget(monkeypatch)
            yield self.prefix

    source = LateBody(
        b'{"choices":[{"message":{"content":"private answer"}}],"usage":{"total_tokens":99}}'
    )
    route = PRIMARY.model_copy(update={"response_s": 5})

    def provider(request):
        if request.url.host == "a":
            return httpx.Response(200, stream=source)
        assert source.closed
        return httpx.Response(200, json={"choices": [{"message": {"content": "fallback"}}]})

    caplog.set_level("INFO", logger=LOG.name)
    routes = (route, BACKUP) if backup else (route,)
    with gateway(provider, *routes) as client:
        reply = client.post(PATH, json=BODY)
        assert source.closed
        assert b"private answer" not in reply.content and "private answer" not in caplog.text
        if backup:
            assert reply.headers["x-ferry-route"] == "backup"
            assert reply.json()["choices"][0]["message"]["content"] == "fallback"
        else:
            assert reply.status_code == 504
            assert reply.json()["error"]["code"] == "upstream_timeout"
    attempts = [json.loads(r.getMessage()) for r in caplog.records if r.name == LOG.name]
    assert attempts[0]["outcome"] == "upstream_timeout" and attempts[0]["usage"] is None


@pytest.mark.parametrize(
    ("status", "expected", "code"),
    [
        (200, 504, "upstream_timeout"),
        (400, 400, "request_rejected"),
        (401, 502, "upstream_configuration"),
    ],
)
def test_late_headers_keep_known_rejections_and_never_read_the_body(
    monkeypatch, status, expected, code
):
    source = Buffered((0, b"private body"))
    route = PRIMARY.model_copy(update={"response_s": 5})

    def provider(request):
        assert request.url.host == "a"
        advance_past_budget(monkeypatch)
        return httpx.Response(status, stream=source)

    routes = (route,) if status == 200 else (route, BACKUP)
    with gateway(provider, *routes) as client:
        reply = client.post(PATH, json=BODY)
        assert reply.status_code == expected
        assert reply.json()["error"]["code"] == code
        assert b"private body" not in reply.content
        assert source.read == 0 and source.closed


def test_late_first_output_after_buffered_noise_can_still_fail_over():
    source = Buffered((0, ROLE), (3, ROLE), (3, TEXT), (0, DONE))
    route = PRIMARY.model_copy(update={"first_token_s": 5})

    def provider(request):
        if request.url.host == "a":
            return delayed(source)
        assert source.closed
        return stream(TEXT, STOP, DONE)

    with gateway(provider, route, BACKUP) as client:
        reply = client.post(PATH, json=ASK)
        assert reply.headers["x-ferry-route"] == "backup"
        assert b"assistant" not in reply.content
        assert reply.content.endswith(DONE)


@pytest.mark.parametrize("committed", [True, False])
def test_abrupt_network_failure_respects_the_commit_point(committed):
    class Dropped(Delayed):
        async def __aiter__(self):
            yield self.prefix
            raise httpx.RemoteProtocolError("private network details")

    source = Dropped(TEXT if committed else ROLE)

    def provider(request):
        return delayed(source) if request.url.host == "a" else stream(TEXT, STOP, DONE)

    with gateway(provider, PRIMARY, BACKUP) as client:
        reply = client.post(PATH, json=ASK)
        assert source.closed
        assert b"private" not in reply.content
        assert (b"connection_failed" in reply.content) == committed
        assert (DONE in reply.content) != committed
        assert reply.headers["x-ferry-route"] == ("primary" if committed else "backup")
