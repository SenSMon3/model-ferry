import json

import httpx
import pytest

from examples.refund_case import run, wait_for_job


@pytest.mark.parametrize(
    ("new_version", "draft", "state"),
    [
        (True, "Ten days.", "refresh_source"),
        (False, "A hundred days.", "rewrite"),
        (False, "Ten days.", "ready_for_review"),
    ],
)
def test_review_gate(new_version, draft, state):
    seen = []
    quote = {"path": "returns.md", "start": 4, "quote": "Ten days.", "revision": "old"}

    def local(req):
        assert req.url.host == "127.0.0.1"
        p = req.url.path
        if p == "/v1/models":
            reply = {"data": [{"id": "local-chat"}]}
        elif p in ("/health", "/api/health"):
            reply = {"status": "ok"}
        elif p == "/v1/answer":
            reply = {"status": "quoted", "citation": quote}
        elif p == "/api/tickets":
            reply = {"id": 4, "version": 0}
        elif p == "/api/tickets/4/suggest":
            reply = {"status": "SUGGESTED"}
        elif p == "/jobs":
            seen.append((req.headers["Idempotency-Key"], json.loads(req.content)))
            reply = {"id": "pending", "deduplicated": len(seen) == 2}
        elif p == "/jobs/pending":
            reply = {"status": "succeeded", "output": draft}
        elif p == "/v1/check":
            assert json.loads(req.content)["citation"] == quote
            reply = {"target": "new" if new_version else "old", "status": "unchanged"}
        else:
            pytest.fail("Unexpected request " + p)
        return httpx.Response(200, json=reply)

    with httpx.Client(transport=httpx.MockTransport(local)) as c:
        receipt = run(c)
    assert len(seen) == 2 and seen[0] == seen[1]
    assert receipt["decision"] == state and receipt["source"] == quote
    assert "draft" not in receipt


def test_terminal_failure():
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"status": "dead"}))
    with httpx.Client(transport=transport) as c:
        with pytest.raises(RuntimeError):
            wait_for_job(c, "bad", 1)
        with pytest.raises(TimeoutError):
            wait_for_job(c, "bad", 0)
