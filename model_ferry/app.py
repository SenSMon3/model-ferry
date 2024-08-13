from fastapi import FastAPI

from .config import Settings, load_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(title="Model Ferry")
    app.state.settings = settings or load_settings()

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    return app
