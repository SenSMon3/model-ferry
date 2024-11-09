import asyncio
import os

import httpx
from fastapi.responses import JSONResponse

from .config import Route, Settings
from .protocol import ChatRequest, error
from .upstream import Failure, check_status, completion


class Gateway:
    def __init__(self, settings: Settings, client: httpx.AsyncClient):
        self.routes = settings.routes
        self.client = client
        self.keys = {}
        for route in self.routes:
            if route.api_key_env:
                key = os.getenv(route.api_key_env)
                if not key or not key.isascii() or any(c.isspace() for c in key):
                    raise ValueError(f"Set a valid token in {route.api_key_env}")
                self.keys[route.name] = key

    def request(self, route: Route, body: ChatRequest, request_id: str) -> httpx.Request:
        headers = {"Accept": "application/json", "X-Request-ID": request_id}
        if route.name in self.keys:
            headers["Authorization"] = f"Bearer {self.keys[route.name]}"
        # Do not inherit incoming credentials, cookies or a previous response's cookies.
        return httpx.Request(
            "POST",
            f"{route.base_url}/chat/completions",
            headers=headers,
            json=body.for_model(route.model),
        )

    async def complete(self, body: ChatRequest, request_id: str) -> JSONResponse:
        routes = [r for r in self.routes if r.alias == body.model]
        if not routes:
            return error(404, "model_not_found", "Unknown model alias.")
        if body.stream:
            return error(400, "unsupported_stream", "Streaming is unavailable.")
        failure = Failure("unavailable", 503)
        for attempt, route in enumerate(routes, 1):
            try:
                data = await self.attempt(route, body, request_id)
            except Failure as exc:
                failure = exc
                if not exc.retry:
                    break
            else:
                headers = {"X-Ferry-Route": route.name, "X-Ferry-Attempts": str(attempt)}
                return JSONResponse(data, headers=headers)
        result = error(failure.status, failure.code, "No completion was available.")
        result.headers["X-Ferry-Attempts"] = str(attempt)
        return result

    async def attempt(self, route: Route, body: ChatRequest, request_id: str) -> dict:
        try:
            async with asyncio.timeout(route.response_s):
                reply = await self.client.send(self.request(route, body, request_id), stream=True)
                try:
                    check_status(reply)
                    return await completion(reply, route.alias)
                finally:
                    await reply.aclose()
        except (TimeoutError, httpx.TimeoutException) as exc:
            raise Failure("upstream_timeout", 504) from exc
        except httpx.HTTPError as exc:
            raise Failure("connection_failed") from exc
