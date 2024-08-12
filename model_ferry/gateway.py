import os

import httpx
from fastapi.responses import JSONResponse

from .config import Route, Settings
from .protocol import ChatRequest, error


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
            reply = await self.client.send(self.request(route, body, request_id))
            reply.raise_for_status()
            data = reply.json()
            if not isinstance(data, dict) or not data.get("choices"):
                raise ValueError("Expected a completion")
            data["model"] = route.alias
            return JSONResponse(data, headers={"X-Ferry-Route": route.name})
        except (ValueError, httpx.HTTPError):
            return error(502, "upstream_error", "The provider did not return a completion.")
