import asyncio
import os

import httpx
from fastapi.responses import JSONResponse

from .config import Route, Settings
from .delivery import Output
from .protocol import ChatRequest, error
from .state import RouteState
from .stream import DONE, packets, prelude
from .tracing import Attempt
from .upstream import Failure, check_status, completion


class Gateway:
    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.states = [RouteState(route) for route in settings.routes]
        self.client = client
        self.keys = {}
        for route in settings.routes:
            if route.api_key_env:
                key = os.getenv(route.api_key_env)
                if not key or not key.isascii() or any(c.isspace() for c in key):
                    raise ValueError(f"Set a valid token in {route.api_key_env}")
                self.keys[route.name] = key

    def request(self, route: Route, body: ChatRequest, request_id: str) -> httpx.Request:
        media = "text/event-stream" if body.stream else "application/json"
        headers = {"Accept": media, "X-Request-ID": request_id}
        if route.name in self.keys:
            headers["Authorization"] = f"Bearer {self.keys[route.name]}"
        # Do not inherit incoming credentials, cookies or a previous response's cookies.
        return httpx.Request(
            "POST",
            f"{route.base_url}/chat/completions",
            headers=headers,
            json=body.for_model(route.model),
        )

    async def complete(self, body: ChatRequest, request_id: str, out: Output) -> None:
        candidates = [state for state in self.states if state.route.alias == body.model]
        if not candidates:
            return await out.respond(error(404, "model_not_found", "Unknown model alias."))
        failure = Failure("capacity_exhausted", 503)
        attempt = 0
        for state in candidates:
            permit = state.enter()
            if permit is None:
                continue
            route = state.route
            attempt += 1
            healthy = None
            trace = Attempt(request_id, attempt, body.stream)
            headers = {"X-Ferry-Route": route.name, "X-Ferry-Attempts": str(attempt)}
            try:
                await self.attempt(route, body, trace, out, headers)
            except asyncio.CancelledError:
                # A shutdown during cleanup cannot undo an already delivered answer.
                if out.finished:
                    trace.outcome = "ok"
                    healthy = True
                raise
            except Failure as exc:
                trace.outcome = exc.code
                healthy = False if exc.retry else None
                if out.started:
                    return await out.interrupted(exc.code)
                failure = exc
                if not exc.retry:
                    break
            else:
                trace.outcome = "ok"
                healthy = True
                return
            finally:
                state.leave(permit, healthy)
                trace.record(route.name)
        if not attempt and all(state.circuit() != "closed" for state in candidates):
            failure = Failure("circuit_open", 503)
        result = error(failure.status, failure.code, "No completion was available.")
        result.headers["X-Ferry-Attempts"] = str(attempt)
        if not attempt:
            result.headers["Retry-After"] = str(min(state.retry_after() for state in candidates))
        await out.respond(result)

    async def attempt(
        self, route: Route, body: ChatRequest, trace: Attempt, out: Output, headers: dict[str, str]
    ) -> None:
        reply = None
        loop = asyncio.get_running_loop()
        deadline = loop.time() + (route.first_token_s if body.stream else route.response_s)

        def check_deadline() -> None:
            # A buffered read can finish without giving the timeout callback a turn.
            if loop.time() >= deadline:
                raise TimeoutError

        try:
            async with asyncio.timeout_at(deadline):
                reply = await self.client.send(
                    self.request(route, body, trace.request_id), stream=True
                )
                # Honor explicit provider rejections before deciding whether a retry is safe.
                check_status(reply)
                check_deadline()
                if body.stream:
                    source = packets(reply, route.alias, check_deadline=check_deadline)
                    prefix = await prelude(source)
                    check_deadline()
                    trace.first_output_ms = trace.elapsed()
                else:
                    data = await completion(reply, route.alias)
                    check_deadline()
                    trace.usage(data.get("usage"))
            if not body.stream:
                return await out.respond(JSONResponse(data, headers=headers))
            await out.begin_stream(headers)
            for packet in prefix:
                trace.usage(packet.usage)
                await out.write(packet.wire)
            deadline = loop.time() + route.idle_s
            while True:
                # Role-only packets and keep-alives cannot extend an idle stream.
                async with asyncio.timeout_at(deadline):
                    packet = await anext(source)
                    check_deadline()
                trace.usage(packet.usage)
                sending = loop.time()
                await out.write(packet.wire, final=packet.wire == DONE)
                if packet.wire == DONE:
                    return
                if packet.output:
                    deadline = loop.time() + route.idle_s
                else:
                    deadline += loop.time() - sending
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise Failure("upstream_timeout", 504) from exc
        except httpx.HTTPError as exc:
            raise Failure("connection_failed") from exc
        finally:
            if reply is not None:
                # Keep cleanup outside the response budgets. A close failure must
                # preserve both a successful final write and any original failure.
                try:
                    async with asyncio.timeout(route.cleanup_s):
                        await reply.aclose()
                except asyncio.CancelledError:
                    trace.cleanup_error = "cancelled"
                    raise
                except (TimeoutError, httpx.TimeoutException):
                    trace.cleanup_error = "timeout"
                except Exception:  # noqa: BLE001 - Third-party transports may raise any error.
                    # Never log the provider response when closing the stream.
                    trace.cleanup_error = "failed"
