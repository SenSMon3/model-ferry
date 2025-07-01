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


def test_role_noise_does_not_keep_an_idle_stream_open():
    class Noisy(Delayed):
        async def __aiter__(self):
            yield TEXT
            for _ in range(10):
                # Stay above the Windows event loop timer resolution.
                await asyncio.sleep(0.03)
                yield ROLE
            yield DONE

    source = Noisy(TEXT)
    route = PRIMARY.model_copy(update={"idle_s": 0.07})
    with gateway(lambda _: delayed(source), route) as client:
        reply = client.post(PATH, json=ASK)
        assert b"upstream_timeout" in reply.content
        assert DONE not in reply.content
        assert source.closed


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
