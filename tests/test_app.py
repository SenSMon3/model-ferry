from fastapi.testclient import TestClient

from model_ferry.app import create_app


def test_health_does_not_probe_upstreams():
    with TestClient(create_app()) as client:
        assert client.get("/health").json() == {"status": "ok"}
