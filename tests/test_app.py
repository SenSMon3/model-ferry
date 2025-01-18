from fastapi.testclient import TestClient

from model_ferry.app import create_app
from model_ferry.config import Route, Settings


def test_health_does_not_probe_upstreams():
    with TestClient(create_app()) as client:
        assert client.get("/health").json() == {"status": "ok"}


def test_models_list_aliases_once_and_keep_route_details_private():
    settings = Settings(
        routes=tuple(
            Route(name=f"host-{i}", model="private", base_url="http://up/v1", alias=alias)
            for i, alias in enumerate(["local-chat", "other", "local-chat"])
        )
    )
    with TestClient(create_app(settings)) as client:
        response = client.get("/v1/models")
        assert [model["id"] for model in response.json()["data"]] == ["local-chat", "other"]
        assert "private" not in response.text
        assert "host-" not in response.text
