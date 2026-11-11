"""A slow upstream close must not change the result already sent to the client."""

import asyncio
import logging

import httpx
import pytest
from test_chat import BACKUP, PRIMARY
from test_delivery import ASK
from test_stream import DONE, TEXT, USAGE, stream
from test_tracing import records

from model_ferry.config import Settings
from model_ferry.delivery import Delivery
from model_ferry.gateway import Gateway
from model_ferry.protocol import ChatRequest
from model_ferry.tracing import LOG


class BlockedClose(httpx.AsyncByteStream):
    def __init__(self, *, partial=False):
        self.partial = partial
        self.reading = asyncio.Event()
        self.closing = asyncio.Event()
        self.stopped = asyncio.Event()

    async def __aiter__(self):
        yield TEXT
        if self.partial:
            self.reading.set()
            await asyncio.Event().wait()
        yield USAGE + DONE

    async def aclose(self):
        self.closing.set()
        try:
            await asyncio.Event().wait()
        finally:
            self.stopped.set()


async def deliver(source, *, status=200, cancel=False):
    final = asyncio.Event()
    writes = []

    def provider(request):
        if request.url.host == "b":
            return stream(TEXT, DONE)
        return httpx.Response(status, stream=source, headers={"content-type": "text/event-stream"})

    async def receive():
        await (source.reading if source.partial else final).wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.body":
            writes.append(message["body"])
            if not message.get("more_body"):
                final.set()

    primary = PRIMARY.model_copy(update={"max_inflight": 1, "cleanup_s": 5 if cancel else 0.03})
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(provider), trust_env=False
    ) as client:
        gateway = Gateway(Settings(routes=(primary, BACKUP)), client)
        body = ChatRequest.model_validate(ASK)
        delivery = Delivery(lambda out: gateway.complete(body, "req", out))
        async with asyncio.timeout(1):
            if cancel:
                task = asyncio.create_task(delivery({"type": "http"}, receive, send))
                await source.closing.wait()
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            else:
                await delivery({"type": "http"}, receive, send)
    assert source.stopped.is_set()
    first, backup = gateway.states
    assert first.inflight == backup.inflight == 0
    assert first.admitted == 1
    return writes, first, backup


@pytest.mark.parametrize("cancel", [False, True])
def test_cleanup_after_final_write_preserves_success_and_usage(caplog, cancel):
    caplog.set_level(logging.INFO, logger=LOG.name)
    writes, first, backup = asyncio.run(deliver(BlockedClose(), cancel=cancel))
    assert writes[-1] == DONE and writes.count(DONE) == 1
    assert b'"error"' not in b"".join(writes)
    assert first.failures == backup.admitted == 0
    [attempt] = records(caplog)
    assert attempt["outcome"] == "ok"
    assert attempt["usage"] == {"total_tokens": 5}
    assert attempt["cleanup_error"] == ("cancelled" if cancel else "timeout")


def test_early_disconnect_still_cancels_while_cleanup_is_bounded(caplog):
    caplog.set_level(logging.INFO, logger=LOG.name)
    writes, first, backup = asyncio.run(deliver(BlockedClose(partial=True)))
    assert len(writes) == 1 and b'"content":"A"' in writes[0]
    assert first.failures == backup.admitted == 0
    [attempt] = records(caplog)
    assert attempt["outcome"] == "cancelled"
    assert attempt["cleanup_error"] == "timeout"


def test_cleanup_timeout_preserves_the_original_preheader_failure(caplog):
    caplog.set_level(logging.INFO, logger=LOG.name)
    writes, first, backup = asyncio.run(deliver(BlockedClose(), status=503))
    assert writes[-1] == DONE and writes.count(DONE) == 1
    assert first.failures == backup.admitted == 1
    failed, success = records(caplog)
    assert failed["outcome"] == "upstream_unavailable"
    assert failed["cleanup_error"] == "timeout"
    assert success["outcome"] == "ok" and success["cleanup_error"] is None


def test_transport_error_during_close_is_private_and_cannot_change_delivery(caplog):
    class FailingClose(BlockedClose):
        async def aclose(self):
            self.stopped.set()
            raise httpx.ReadError("private provider error")

    caplog.set_level(logging.INFO, logger=LOG.name)
    writes, first, backup = asyncio.run(deliver(FailingClose()))
    assert writes[-1] == DONE and writes.count(DONE) == 1
    assert first.failures == backup.admitted == 0
    [attempt] = records(caplog)
    assert attempt["outcome"] == "ok" and attempt["cleanup_error"] == "failed"
    assert "private" not in str(attempt)
