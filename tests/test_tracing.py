import json
import logging

import httpx
from test_chat import BACKUP, BODY, COMPLETION, PATH, PRIMARY, gateway
from test_delivery import ASK
from test_stream import DONE, STOP, TEXT, USAGE, stream

from model_ferry.tracing import LOG


def records(caplog):
    return [json.loads(r.getMessage()) for r in caplog.records if r.name == LOG.name]


def test_logs_allowlisted_counts_without_request_or_response_text(caplog):
    usage = {
        "prompt_tokens": 4,
        "completion_tokens": -1,
        "total_tokens": True,
        "metadata": "private metadata",
        "provider_detail": {"reasoning": "secret"},
    }
    caplog.set_level(logging.INFO, logger=LOG.name)
    with gateway(lambda _: httpx.Response(200, json={**COMPLETION, "usage": usage})) as client:
        reply = client.post(PATH, json=BODY, headers={"Authorization": "Bearer secret"})
    [entry] = records(caplog)
    assert entry["request_id"] == reply.headers["x-request-id"]
    assert entry["usage"] == {"prompt_tokens": 4}
    assert entry["elapsed_ms"] >= 0 and entry["first_output_ms"] is None
    assert all(value not in str(entry) for value in ("private", "secret", "hello", "hidden"))


def test_retry_and_stream_usage_share_an_id_but_have_distinct_timings(caplog):
    caplog.set_level(logging.INFO, logger=LOG.name)

    def provider(request):
        if request.url.host == "a":
            raise httpx.ConnectError("private details")
        return stream(TEXT, STOP, USAGE, DONE)

    with gateway(provider, PRIMARY, BACKUP) as client:
        reply = client.post(PATH, json=ASK)
    first, second = records(caplog)
    assert first["request_id"] == second["request_id"] == reply.headers["x-request-id"]
    assert first["outcome"] == "connection_failed" and first["usage"] is None
    assert "private" not in str(first)
    assert second["attempt"] == 2 and second["usage"] == {"total_tokens": 5}
    assert 0 <= second["first_output_ms"] <= second["elapsed_ms"]
