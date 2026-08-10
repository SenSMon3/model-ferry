from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError

from .config import Settings, load_settings
from .delivery import Delivery
from .gateway import Gateway
from .intake import BodyLimit, TooLarge
from .protocol import ChatRequest, error
from .tracing import RequestID


def create_app(
    settings: Settings | None = None, *, transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with httpx.AsyncClient(
            transport=transport, trust_env=False, timeout=None, follow_redirects=False
        ) as client:
            app.state.gateway = Gateway(app.state.settings, client)
            yield

    app = FastAPI(title="Model Ferry", lifespan=lifespan)
    app.add_middleware(BodyLimit)
    app.add_middleware(RequestID)
    app.state.settings = settings or load_settings()

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        return error(400, "invalid_request", "Check model, messages and stream.")

    @app.exception_handler(TooLarge)
    async def oversized(request: Request, exc: TooLarge):
        return error(413, "request_too_large", "The request body exceeds the byte limit.")

    @app.post("/v1/chat/completions")
    async def complete(body: ChatRequest, request: Request):
        return Delivery(lambda out: app.state.gateway.complete(body, request.state.request_id, out))

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/status")
    async def status():
        return {"routes": [state.snapshot() for state in app.state.gateway.states]}

    @app.get("/v1/models")
    async def models():
        aliases = dict.fromkeys(route.alias for route in app.state.settings.routes)
        return {
            "object": "list",
            "data": [
                {"id": alias, "object": "model", "created": 0, "owned_by": "model-ferry"}
                for alias in aliases
            ],
        }

    return app
