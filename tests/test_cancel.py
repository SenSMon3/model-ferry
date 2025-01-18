import asyncio

import httpx
import pytest
from test_chat import BACKUP, PRIMARY
from test_delivery import ASK, Delayed, delayed
from test_stream import ROLE, TEXT

from model_ferry.config import Settings
from model_ferry.delivery import Delivery
from model_ferry.gateway import Gateway
from model_ferry.protocol import ChatRequest


@pytest.mark.parametrize("prefix", [ROLE, TEXT])
def test_disconnect_interrupts_upstream_both_before_and_after_output(prefix):
    async def scenario():
        reading = asyncio.Event()

        class Waiting(Delayed):
            async def __aiter__(self):
                yield self.prefix
                reading.set()
                await asyncio.Event().wait()

        async def receive():
            await reading.wait()
            return {"type": "http.disconnect"}

        writes = []

        async def send(message):
            writes.append(message)

        source = Waiting(prefix)
        transport = httpx.MockTransport(lambda req: delayed(source))
        async with httpx.AsyncClient(transport=transport) as client:
            gateway = Gateway(Settings(routes=(PRIMARY, BACKUP)), client)
            body = ChatRequest.model_validate(ASK)
            delivery = Delivery(lambda out: gateway.complete(body, "req", out))
            await asyncio.wait_for(delivery({"type": "http"}, receive, send), 1)
            assert source.closed
            assert (len(writes) > 0) == (prefix == TEXT)
            assert gateway.states[0].failures == gateway.states[0].inflight == 0
            assert gateway.states[1].admitted == 0

    asyncio.run(scenario())


def test_closed_transport_during_send_releases_the_slot():
    async def scenario():
        async def receive():
            await asyncio.Event().wait()

        async def send(message):
            raise BrokenPipeError

        source = Delayed(TEXT)
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: delayed(source))) as c:
            gateway = Gateway(Settings(routes=(PRIMARY,)), c)
            body = ChatRequest.model_validate(ASK)
            delivery = Delivery(lambda out: gateway.complete(body, "req", out))
            await asyncio.wait_for(delivery({"type": "http"}, receive, send), 1)
            assert source.closed
            assert gateway.states[0].inflight == gateway.states[0].failures == 0

    asyncio.run(scenario())
