import json

import pytest
from test_chat import BODY, PATH, gateway

HEADERS = {"content-type": "application/json"}


def test_chunked_request_cannot_bypass_byte_limit(monkeypatch):
    monkeypatch.setattr("model_ferry.intake.MAX_REQUEST_BYTES", 32)
    raw = json.dumps(BODY).encode()
    with gateway(lambda _: pytest.fail("provider was called")) as client:
        response = client.post(PATH, content=iter([raw[:20], raw[20:]]), headers=HEADERS)
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "request_too_large"
        assert len(response.headers["x-request-id"]) == 32


@pytest.mark.parametrize("data", [b"NaN", b"1e9999", b'"\\ud800"'])
def test_invalid_provider_options_are_rejected_locally(data):
    raw = json.dumps(BODY).encode()[:-1] + b',"option":' + data + b"}"
    with gateway(lambda _: pytest.fail("provider was called")) as client:
        response = client.post(PATH, content=raw, headers=HEADERS)
        assert response.status_code == 400
        assert "private" not in response.text
