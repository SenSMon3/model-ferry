import json

import httpx
import pytest
from fastapi.testclient import TestClient

from model_ferry.app import create_app
from model_ferry.config import Route, Settings

PATH = "/v1/chat/completions"
BODY = {"model": "local-chat", "messages": [{"role": "user", "content": "private question"}]}
PRIMARY = Route(name="primary", model="hidden", base_url="http://a/v1")
BACKUP = Route(name="backup", model="second", base_url="http://b/v1")
COMPLETION = {
    "object": "chat.completion",
    "id": "chatcmpl-test",
    "model": PRIMARY.model,
    "created": 1,
    "choices": [
        {"message": {"role": "assistant", "content": "hello"}, "index": 0, "finish_reason": "stop"}
    ],
}


def gateway(handler, *routes):
    settings = Settings(routes=routes or (PRIMARY,))
    return TestClient(create_app(settings, transport=httpx.MockTransport(handler)))


def test_maps_model_preserves_extensions_and_does_not_forward_credentials(monkeypatch):
    monkeypatch.setenv("FAKE_TOKEN", "test-token")
    route = PRIMARY.model_copy(update={"api_key_env": "FAKE_TOKEN"})

    def provider(request):
        assert str(request.url) == "http://a/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer test-token"
        assert "cookie" not in request.headers
        assert json.loads(request.content) == {
            **BODY,
            "model": "hidden",
            "stream": False,
            "seed": 0,
        }
        return httpx.Response(200, json=COMPLETION, headers={"set-cookie": "sticky=1"})

    with gateway(provider, route) as client:
        for _ in range(2):
            reply = client.post(
                PATH, json={**BODY, "seed": 0}, headers={"Authorization": "private"}
            )
            assert reply.json() == {**COMPLETION, "model": "local-chat"}
            assert reply.headers["x-ferry-route"] == "primary"
            assert "set-cookie" not in reply.headers


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"messages": []}, 400),
        ({"stream": "secret"}, 400),
        ({"model": "unknown"}, 404),
    ],
)
def test_bad_inputs_never_reach_provider_or_echo_body(change, status):
    with gateway(lambda request: pytest.fail("unexpected call")) as client:
        reply = client.post(PATH, json={**BODY, **change})
        assert reply.status_code == status
        assert "secret" not in reply.text and "private" not in reply.text
        assert reply.json()["error"]["type"] == "invalid_request_error"


def test_upstream_error_is_sanitized():
    with gateway(lambda _: httpx.Response(503, text="private metadata")) as client:
        reply = client.post(PATH, json=BODY)
        assert reply.status_code == 502
        assert "private" not in reply.text


def test_server_generated_request_ids_reach_both_sides_even_on_error():
    observed = []

    def provider(request):
        observed.append(request.headers["x-request-id"])
        return httpx.Response(502)

    with gateway(provider) as client:
        reply = client.post(PATH, json=BODY, headers={"X-Request-ID": "untrusted"})
        invalid = client.post(PATH, json={})
        assert observed == [reply.headers["x-request-id"]]
        assert len(observed[0]) == 32
        assert invalid.headers["x-request-id"] != observed[0]


@pytest.mark.parametrize(
    "format_option",
    [
        {"type": "json_object"},
        {
            "type": "json_schema",
            "json_schema": {"name": "suggestion", "schema": {"type": "object"}},
        },
    ],
)
def test_structured_output_is_a_string_and_its_format_passes_through(format_option):
    evidence = "charged twice"
    content = json.dumps(
        {
            "category": "BILLING",
            "priority": "NORMAL",
            "reason": "Duplicate payment.",
            "evidence": evidence,
        }
    )
    messages = [
        {"role": "system", "content": "Return JSON."},
        {"role": "user", "content": json.dumps({"title": "Invoice", "body": evidence})},
    ]

    def provider(request):
        data = json.loads(request.content)
        assert data["response_format"] == format_option
        assert data["messages"] == messages
        message = {"role": "assistant", "content": content}
        return httpx.Response(200, json={**COMPLETION, "choices": [{"message": message}]})

    with gateway(provider) as client:
        reply = client.post(
            PATH,
            json={
                **BODY,
                "messages": messages,
                "response_format": format_option,
                "stream": False,
            },
        )
        assert reply.json()["choices"][0]["message"]["content"] == content


@pytest.mark.parametrize(
    "data",
    [
        b"not JSON",
        b"null",
        b'{"choices":[{}]}',
        b'{"choices":"oops"}',
        b'{"choices":[{"message":{"content":NaN}}]}',
        b'{"error":"private"}',
    ],
)
def test_reject_malformed_completions(data):
    with gateway(lambda _: httpx.Response(200, content=data)) as client:
        reply = client.post(PATH, json=BODY)
        assert reply.status_code == 502
        assert reply.json()["error"]["code"] == "invalid_response"


def test_enforce_response_limit_even_without_trusting_content_length(monkeypatch):
    monkeypatch.setattr("model_ferry.upstream.MAX_JSON_BYTES", 16)
    with gateway(lambda _: httpx.Response(200, json=COMPLETION)) as client:
        reply = client.post(PATH, json=BODY)
        assert reply.json()["error"]["code"] == "response_too_large"


def test_non_stream_deadline_includes_response_headers():
    import asyncio

    async def stalled(request):
        await asyncio.sleep(5)
        return httpx.Response(200, json=COMPLETION)

    with gateway(stalled, PRIMARY.model_copy(update={"response_s": 0.03})) as client:
        reply = client.post(PATH, json=BODY)
        assert reply.status_code == 504


@pytest.mark.parametrize("status", [408, 429, 500, 503])
def test_transient_errors_try_next_matching_route_once(status):
    seen = []

    def provider(request):
        seen.append((request.url.host, request.headers["x-request-id"]))
        if request.url.host == "a":
            return httpx.Response(status)
        assert json.loads(request.content)["model"] == "second"
        return httpx.Response(200, json=COMPLETION)

    different = Route(name="elsewhere", alias="different", model="x", base_url="http://x/v1")
    with gateway(provider, PRIMARY, different, BACKUP) as client:
        reply = client.post(PATH, json=BODY)
        request_id = reply.headers["x-request-id"]
        assert seen == [("a", request_id), ("b", request_id)]
        assert reply.headers["x-ferry-attempts"] == "2"
        assert reply.headers["x-ferry-route"] == "backup"


@pytest.mark.parametrize(("status", "result"), [(307, 502), (400, 400), (401, 502), (422, 422)])
def test_rejection_does_not_replay_a_prompt_elsewhere(status, result):
    def provider(request):
        assert request.url.host == "a"
        return httpx.Response(status, headers={"location": "http://b/v1"})

    with gateway(provider, PRIMARY, BACKUP) as client:
        reply = client.post(PATH, json=BODY)
        assert reply.status_code == result
        assert reply.headers["x-ferry-attempts"] == "1"
