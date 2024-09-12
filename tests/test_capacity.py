import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import httpx
import pytest

from test_chat import BACKUP, BODY, COMPLETION, PATH, PRIMARY, gateway

SINGLE = PRIMARY.model_copy(update={"max_inflight": 1})


@pytest.mark.parametrize("backup", [False, True])
def test_busy_route_gives_immediate_backpressure_or_falls_through(backup):
    started, release = Event(), Event()

    async def provider(request):
        if request.url.host == "a":
            started.set()
            assert await asyncio.to_thread(release.wait, 3)
        return httpx.Response(200, json=COMPLETION)

    routes = (SINGLE, BACKUP) if backup else (SINGLE,)
    with gateway(provider, *routes) as client, ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(client.post, PATH, json=BODY)
        try:
            assert started.wait(2)
            second = client.post(PATH, json=BODY)
            if backup:
                assert second.headers["x-ferry-route"] == "backup"
                assert second.headers["x-ferry-attempts"] == "1"
            else:
                assert second.status_code == 503
                assert second.headers["retry-after"] == "1"
                assert second.headers["x-ferry-attempts"] == "0"
            status = client.get("/status")
            assert "hidden" not in status.text and "http://" not in status.text
            state = status.json()["routes"][0]
            assert state["inflight"] == state["busy"] == state["admitted"] == 1
        finally:
            release.set()
        assert first.result().status_code == 200
        assert client.get("/status").json()["routes"][0]["inflight"] == 0
