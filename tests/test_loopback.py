"""A buffered ASGI test transport cannot catch these streaming regressions."""

import asyncio
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from test_chat import PATH
from test_delivery import ASK, delayed
from test_stream import DONE, ROLE, STOP, TEXT

from lab.loopback import serve
from model_ferry.app import create_app
from model_ferry.config import Route, Settings


def settings_for(base):
    return Settings(
        routes=(Route(name="wire", base_url=f"{base}/v1", model="mock", max_inflight=1),)
    )


@pytest.mark.parametrize("before_output", [False, True])
def test_real_disconnect_cancels_the_provider_even_if_no_token_arrived(before_output):
    async def scenario():
        provider = FastAPI()
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def generate():
            try:
                yield ROLE if before_output else TEXT
                started.set()
                await asyncio.Event().wait()
            finally:
                stopped.set()

        @provider.post(PATH)
        async def chat():
            return StreamingResponse(generate(), media_type="text/event-stream")

        async with (
            serve(provider) as upstream,
            serve(create_app(settings_for(upstream))) as base,
            httpx.AsyncClient(base_url=base, trust_env=False, timeout=3) as client,
        ):
            request = client.build_request("POST", PATH, json=ASK)
            pending = asyncio.create_task(client.send(request, stream=True))
            await asyncio.wait_for(started.wait(), 2)
            if before_output:
                assert not pending.done()
                pending.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await pending
            else:
                response = await asyncio.wait_for(pending, 1)
                first = await anext(response.aiter_lines())
                assert '"content":"A"' in first
                overflow = await client.post(PATH, json=ASK)
                assert overflow.status_code == 503
                await response.aclose()
            await asyncio.wait_for(stopped.wait(), 2)
            state = (await client.get("/status")).json()["routes"][0]
            assert state["inflight"] == state["failures"] == 0

    asyncio.run(scenario())


def test_first_line_is_delivered_while_upstream_is_waiting_for_the_reader():
    async def scenario():
        provider = FastAPI()
        release = asyncio.Event()

        async def generate():
            yield TEXT
            await release.wait()
            yield STOP + DONE

        @provider.post(PATH)
        async def chat():
            return StreamingResponse(generate(), media_type="text/event-stream")

        async with (
            serve(provider) as upstream,
            serve(create_app(settings_for(upstream))) as base,
            httpx.AsyncClient(base_url=base, trust_env=False, timeout=2) as client,
            client.stream("POST", PATH, json=ASK) as response,
        ):
            lines = response.aiter_lines()
            assert '"content":"A"' in await anext(lines)
            release.set()
            assert "data: [DONE]" in [line async for line in lines]

    asyncio.run(scenario())


def test_completed_stream_finishes_upstream_cleanup_and_closes_the_circuit(monkeypatch):
    async def scenario():
        release = asyncio.Event()
        closed = asyncio.Event()
        now = 100.0
        monkeypatch.setattr("model_ferry.state.time", SimpleNamespace(monotonic=lambda: now))

        class Probe(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield TEXT + DONE

            async def aclose(self):
                await release.wait()
                closed.set()

        route = Route(name="wire", base_url="http://mock/v1", model="mock", failure_limit=1)
        replies = iter((httpx.Response(503), delayed(Probe())))
        provider = httpx.MockTransport(lambda _: next(replies))
        app = create_app(Settings(routes=(route,)), transport=provider)
        async with (
            serve(app) as base,
            httpx.AsyncClient(base_url=base, trust_env=False, timeout=2) as client,
        ):
            assert (await client.post(PATH, json=ASK)).status_code == 502
            assert (await client.get("/status")).json()["routes"][0]["circuit"] == "open"
            now += route.cooldown_s
            try:
                reply = await client.post(PATH, json=ASK)
                assert reply.content.endswith(DONE)
                # Uvicorn now reports http.disconnect even on a healthy connection.
                pending = (await client.get("/status")).json()["routes"][0]
                assert pending["probing"] and pending["inflight"] == 1
            finally:
                release.set()
            await asyncio.wait_for(closed.wait(), 1)
            final = (await client.get("/status")).json()["routes"][0]
            assert final["circuit"] == "closed"
            assert final["inflight"] == final["failures"] == 0

    asyncio.run(scenario())
