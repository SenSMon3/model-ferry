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
        route = next((r for r in self.routes if r.alias == body.model), None)
        if route is None:
            return error(404, "model_not_found", "Unknown model alias.")
        if body.stream:
            return error(400, "unsupported_stream", "Streaming is unavailable.")
        try:
            async with asyncio.timeout(route.response_s):
                reply = await self.client.send(self.request(route, body, request_id), stream=True)
                try:
                    check_status(reply)
                    data = await completion(reply, route.alias)
                finally:
                    await reply.aclose()
            return JSONResponse(data, headers={"X-Ferry-Route": route.name})
        except (TimeoutError, httpx.TimeoutException):
            return error(504, "upstream_timeout", "The provider timed out.")
        except httpx.HTTPError:
            return error(502, "connection_failed", "The provider connection failed.")
        except Failure as exc:
            return error(exc.status, exc.code, "The provider did not return a completion.")
