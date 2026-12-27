"""Exercise the four local services with a controlled change during model inference."""

from __future__ import annotations

import asyncio
import os
import secrets
import shutil
import socket
import subprocess
from contextlib import AsyncExitStack, ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TYPE_CHECKING
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException

from examples.refund_case import QUESTION, Services, run
from model_ferry.app import create_app
from model_ferry.config import Route, Settings

from .loopback import serve
from .refund import REVISIONS, SCENARIOS, Scenario, citation, response

if TYPE_CHECKING:
    from source_window.store import Store


def ports() -> tuple[int, int, int]:
    with ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(3)]
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        desk, queue, redis = (sock.getsockname()[1] for sock in sockets)
        return desk, queue, redis


def stop(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=4)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


async def ready(port: int, process: subprocess.Popen) -> None:
    # Queue clients fail fast on connection refusal. Do not race Redis startup.
    try:
        async with asyncio.timeout(10):
            while process.poll() is None:
                try:
                    _, writer = await asyncio.open_connection("127.0.0.1", port)
                except OSError:
                    await asyncio.sleep(0.05)
                    continue
                writer.close()
                await writer.wait_closed()
                return
            raise RuntimeError("Redis exited during startup")
    except TimeoutError as exc:
        raise RuntimeError("Timed out waiting for Redis") from exc


async def launch(
    stack: AsyncExitStack, root: Path, tmp: Path, ferry: str, redis_port: int | None
) -> tuple[str, str]:
    jar = root / "triage-desk/target/triage-desk.jar"
    node = root / "redis-inference-queue"
    if not jar.is_file() or not (node / "node_modules/@redis/client").is_dir():
        raise RuntimeError("Build Triage Desk and run npm ci in the queue checkout first")
    desk_port, api_port, free = ports()
    children = {}
    # Do not pass the caller's provider keys, JVM arguments or database URL to the children.
    base = {k: os.environ[k] for k in ("PATH", "SystemRoot", "TEMP", "TMP") if k in os.environ}

    def start(name, executable, *args, env=None, config=None):
        path = shutil.which(executable)
        if not path:
            raise RuntimeError(f"{executable} is required for the local experiment")
        process = subprocess.Popen(
            [path, *args],
            cwd=tmp,
            env={**base, **(env or {})},
            stdin=subprocess.PIPE if config else subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
        )
        children[name] = process
        stack.callback(stop, process)
        if config:
            with process.stdin as pipe:
                pipe.write(config.encode("ascii"))

    if redis_port is None:
        redis_port = free
        password = secrets.token_hex(24)
        start(
            "Redis",
            "redis-server",
            "-",
            config=(
                f"bind 127.0.0.1\nport {redis_port}\nrequirepass {password}\n"
                'save ""\nappendonly no\n'
            ),
        )
        await ready(redis_port, children["Redis"])
    else:
        password = os.environ.get("REFUND_REDIS_PASSWORD", "")
    auth = f":{quote(password, safe='')}@" if password else ""
    env = {
        "PORT": str(api_port),
        "QUEUE_NAMESPACE": "refund-" + secrets.token_hex(12),
        "REDIS_URL": f"redis://{auth}127.0.0.1:{redis_port}",
        "OPENAI_BASE_URL": ferry + "/v1",
        "OPENAI_MODEL": "local-chat",
        "MAX_ATTEMPTS": "1",
        "REQUEST_TIMEOUT_MS": "10000",
    }
    start(
        "Triage Desk",
        "java",
        f"-Djava.io.tmpdir={tmp}",
        "-jar",
        jar,
        "--server.address=127.0.0.1",
        f"--server.port={desk_port}",
        "--spring.datasource.url=jdbc:h2:mem:refund",
    )
    start("Job API", "node", node / "src/api.ts", env=env)
    start("Worker", "node", node / "src/worker.ts", env=env)
    desk, queue = f"http://127.0.0.1:{desk_port}", f"http://127.0.0.1:{api_port}"
    async with httpx.AsyncClient(timeout=1, trust_env=False) as client:
        try:
            async with asyncio.timeout(45):
                while True:
                    for name, process in children.items():
                        if process.poll() is not None:
                            raise RuntimeError(f"{name} exited during startup")
                    try:
                        (await client.get(desk + "/api/health")).raise_for_status()
                        health = (await client.get(queue + "/health")).raise_for_status().json()
                        if health["queue"]["workers"] == 1:
                            return desk, queue
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.1)
        except TimeoutError as exc:
            raise RuntimeError("Timed out waiting for the desk, job API and worker") from exc


def collect(services: Services) -> tuple[int, str, dict]:
    with httpx.Client(timeout=15, trust_env=False) as client:
        health = services.queue + "/health"
        before = client.get(health).raise_for_status().json()["totals"]
        receipt = run(client, seconds=20, services=services)
        job = services.queue + "/jobs/" + receipt["job"]
        events = client.get(job + "/events").raise_for_status().json()["events"]
        if [e["type"] for e in events] != ["submitted", "started", "succeeded"]:
            raise RuntimeError("Unexpected job history")
        draft = client.get(job).raise_for_status().json()["output"]
        after = client.get(health).raise_for_status().json()["totals"]
        jobs = after["submitted"] - before["submitted"]
        duplicates = after["duplicates"] - before["duplicates"]
        active = (
            client.post(services.sources + "/v1/answer", json={"query": QUESTION})
            .raise_for_status()
            .json()["citation"]
        )
        return (
            receipt["ticket"],
            receipt["job"],
            {
                "route_status": receipt["route_status"],
                "source": receipt["source"],
                "active": active,
                "draft": draft,
                "source_check": receipt["source_check"],
                "verbatim": receipt["verbatim"],
                "submissions": jobs + duplicates,
                "jobs": jobs,
                "decision": receipt["decision"],
            },
        )


async def record(services: Services, db: Store, script: FastAPI) -> list[dict]:
    rows = []
    tickets, jobs = set(), set()
    for name, case in SCENARIOS.items():
        db.checkout(REVISIONS[case.days])
        script.state.case = case
        script.state.calls = 0
        try:
            ticket, job, row = await asyncio.to_thread(collect, services)
        finally:
            script.state.case = None
        if ticket in tickets or job in jobs:
            raise RuntimeError("Two different cases shared a ticket or job")
        tickets.add(ticket)
        jobs.add(job)
        rows.append({"id": name, **row, "provider_calls": script.state.calls})
    return rows


def scripted_provider(db: Store) -> FastAPI:
    app = FastAPI()
    app.state.case = None

    @app.post("/v1/chat/completions")
    async def completion(body: dict):
        case: Scenario | None = app.state.case
        if case is None:
            raise HTTPException(409, "No active ticket")
        app.state.calls += 1
        messages = body.get("messages")
        if (
            body.get("model") != "refund-fixture"
            or not isinstance(messages, list)
            or len(messages) != 1
            or not isinstance(messages[0], dict)
            or messages[0].get("role") != "user"
            or not isinstance(messages[0].get("content"), str)
            or not messages[0]["content"].endswith("\n" + citation(case.days)["quote"])
        ):
            raise HTTPException(422, "Unexpected model request")
        # The worker has already sent its prompt. Change the active revision before replying.
        if case.update:
            db.checkout(REVISIONS["three"])
        message = {"role": "assistant", "content": response(case)}
        return {
            "id": "chatcmpl-refund",
            "model": "refund-fixture",
            "object": "chat.completion",
            "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
        }

    return app


async def capture(root: Path, redis_port: int | None) -> dict:
    from source_window.api import create_app as source_api
    from source_window.store import Store
    from source_window.text import load_folder

    async with AsyncExitStack() as stack:
        tmp = Path(stack.enter_context(TemporaryDirectory(prefix="refund-")))
        path = tmp / "handbook.sqlite"
        db = stack.enter_context(Store(path))
        for version, days in (("v1", "ten"), ("v2", "three")):
            documents = load_folder(root / "source-window/examples" / version)
            if db.publish(documents) != REVISIONS[days]:
                raise RuntimeError(f"The {version} example handbook differs from the fixture")
        sources = await stack.enter_async_context(serve(source_api(path)))
        script = scripted_provider(db)
        upstream = await stack.enter_async_context(serve(script))
        route = Route(name="fixture", model="refund-fixture", base_url=upstream + "/v1")
        ferry = await stack.enter_async_context(serve(create_app(Settings(routes=(route,)))))
        desk, queue = await launch(stack, root, tmp, ferry, redis_port)
        cases = await record(Services(ferry, queue, desk, sources), db, script)
        return {"schema": 1, "provider": "scripted", "question": QUESTION, "cases": cases}
