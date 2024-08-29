from fastapi import FastAPI

from .config import Settings, load_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="Model Ferry")
    app.state.settings = settings or load_settings()

    @app.get("/health")
    async def health():
        return {"status": "ok"}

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
