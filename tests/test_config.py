from pathlib import Path

import pytest
from pydantic import ValidationError

from model_ferry.config import Route, Settings, load_settings


def test_file_wins_over_environment(monkeypatch):
    monkeypatch.setenv("FERRY_BASE_URL", "http://localhost:7000/proxy/v1/")
    monkeypatch.setenv("FERRY_MODEL", "dev-tag")
    route = load_settings().routes[0]
    assert route.model == "dev-tag"
    assert route.base_url == "http://localhost:7000/proxy/v1"
    example = load_settings(Path("examples/ollama.toml"))
    assert example.routes[0].model == "qwen2:7b"


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/v1",
        "http:///v1",
        "https://example.org",
        "http://a/v1?key=secret",
        "http://foo:secret@localhost/v1",
        "http://a/v1#secret",
        "http://a:99999/v1",
    ],
)
def test_reject_ambiguous_url_without_echoing_secrets(url):
    with pytest.raises(ValidationError) as error:
        Route(name="primary", base_url=url, model="a")
    assert "secret" not in str(error.value)


def test_duplicate_names_and_unknown_keys_fail_closed():
    route = Route(name="one", base_url="http://localhost/v1", model="a")
    with pytest.raises(ValidationError, match="unique"):
        Settings(routes=(route, route))
    with pytest.raises(ValidationError):
        Route(**route.model_dump(), api_key="never-store-here")
