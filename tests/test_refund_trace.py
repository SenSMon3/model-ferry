"""Replay the two recorded tickets without a database or model server."""

import json
from pathlib import Path

import httpx
import pytest

from examples.refund_case import QUESTION, run

TRACE = Path(__file__).resolve().parents[1] / "examples" / "refund-trace.json"
RECORDING = json.loads(TRACE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", RECORDING["cases"], ids=["revised", "paraphrased"])
def test_recorded_service_responses_reproduce_the_decision(case):
    ticket, job = case["ticket"], case["job"]
    submitted = []
    events = {item["event"]: item for item in case["events"]}
    assert RECORDING["input"] == QUESTION
    assert case["gateway"]["outcome"] == "ok"
    assert case["queue"][-1]["type"] == "succeeded"
    assert events["job_queued"]["id"] == events["job_reused"]["id"] == job
    assert events["citation_checked"]["target"] == case["current"]["revision"]

    def respond(req):
        assert req.url.host == "127.0.0.1"
        path = req.url.path
        if path == "/v1/models":
            body = {"data": [{"id": "local-chat"}]}
        elif path in ("/health", "/api/health"):
            body = {"status": "ok"}
        elif path == "/v1/answer":
            body = {"status": "quoted", "citation": case["source"]}
        elif path == "/api/tickets":
            body = {"id": ticket, "version": 0}
        elif path == f"/api/tickets/{ticket}/suggest":
            body = {"status": case["routeStatus"]}
        elif path == "/jobs":
            submitted.append((req.headers["Idempotency-Key"], json.loads(req.content)))
            event = events["job_reused" if len(submitted) == 2 else "job_queued"]
            return httpx.Response(
                event["http"], json={"id": event["id"], "deduplicated": len(submitted) == 2}
            )
        elif path == f"/jobs/{job}":
            body = {"status": "succeeded", "output": case["draft"]}
        elif path == "/v1/check":
            assert json.loads(req.content)["citation"] == case["source"]
            body = {"target": case["current"]["revision"], "status": case["sourceCheck"]}
        else:
            pytest.fail(f"Unexpected request to {path}")
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        receipt = run(client)
    assert len(submitted) == 2 and submitted[0] == submitted[1]
    assert receipt["retry_reused_job"]
    assert receipt["verbatim"] is case["verbatim"]
    assert receipt["decision"] == case["decision"] == events["decision"]["decision"]
