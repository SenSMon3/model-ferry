import asyncio
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, nullcontext

import uvicorn
from fastapi import FastAPI


class LocalServer(uvicorn.Server):
    def capture_signals(self):
        # The outer experiment owns process signals, including Ctrl-C.
        return nullcontext()


@asynccontextmanager
async def serve(app: FastAPI) -> AsyncIterator[str]:
    """Bind an ephemeral loopback port before startup to avoid port races."""
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=0,
        access_log=False,
        log_config=None,
        loop="asyncio",
        ws="none",
        lifespan="on",
        timeout_graceful_shutdown=2,
    )
    server = LocalServer(config)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(5):
                while not server.started:
                    if task.done():
                        task.result()
                        raise RuntimeError("Local server exited during startup")
                    await asyncio.sleep(0.005)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            await task
