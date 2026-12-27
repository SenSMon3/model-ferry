"""Run one fictional support ticket through four loopback services."""

from __future__ import annotations

import argparse
import json
import time
from typing import TYPE_CHECKING, NamedTuple
from uuid import uuid4

if TYPE_CHECKING:
    import httpx

FERRY = "http://127.0.0.1:8311"
QUEUE = "http://127.0.0.1:8312"
DESK = "http://127.0.0.1:8313"
SOURCES = "http://127.0.0.1:8314"
QUESTION = "How long do refunds take to reach the original payment method?"


class Services(NamedTuple):
    ferry: str
    queue: str
    desk: str
    sources: str


def review(citation: dict, current: dict, draft: str) -> tuple[bool, str]:
    """Even a perfect copy is stale if the active handbook changed."""
    identical = draft.strip() == citation["quote"]
    if current["status"] != "unchanged" or current["target"] != citation["revision"]:
        return identical, "refresh_source"
    return identical, "ready_for_review" if identical else "rewrite"


def wait_for_job(
    client: httpx.Client, job_id: str, seconds: float, *, queue: str | None = None
) -> str:
    deadline = time.monotonic() + seconds
    url = (queue or QUEUE) + "/jobs/" + job_id
    while (left := deadline - time.monotonic()) > 0:
        row = client.get(url, timeout=min(left, 5)).raise_for_status().json()
        if row["status"] == "succeeded":
            return row["output"]
        if row["status"] == "dead":
            raise RuntimeError("The worker ran out of attempts")
        time.sleep(min(left, 0.2))
    raise TimeoutError("The job is still pending")


def run(client: httpx.Client, seconds: float = 90, *, services: Services | None = None) -> dict:
    services = services or Services(FERRY, QUEUE, DESK, SOURCES)
    models = client.get(services.ferry + "/v1/models").raise_for_status().json()["data"]
    if not any(m["id"] == "local-chat" for m in models):
        raise RuntimeError("Missing local-chat alias")
    for url in (services.queue + "/health", services.desk + "/api/health"):
        client.get(url).raise_for_status()
    result = (
        client.post(services.sources + "/v1/answer", json={"query": QUESTION})
        .raise_for_status()
        .json()
    )
    citation = result.get("citation")
    if result["status"] != "quoted" or not citation:
        raise RuntimeError("No quote. Index the support handbook before running the example.")
    if citation["path"] != "returns.md" or citation["start"] != 4:
        raise RuntimeError("Expected the sample refund policy in returns.md")
    ticket = (
        client.post(
            services.desk + "/api/tickets", json={"title": "Refund timing", "body": QUESTION}
        )
        .raise_for_status()
        .json()
    )
    candidate = (
        client.post(
            f"{services.desk}/api/tickets/{ticket['id']}/suggest",
            json={"version": ticket["version"]},
        )
        .raise_for_status()
        .json()
    )
    headers = {"Idempotency-Key": "refund-" + uuid4().hex}
    body = {
        "prompt": "Copy the following sentence exactly. Return only the sentence.\n"
        + citation["quote"]
    }
    jobs = services.queue + "/jobs"
    job = client.post(jobs, headers=headers, json=body).raise_for_status().json()
    again = client.post(jobs, headers=headers, json=body).raise_for_status().json()
    if job["id"] != again["id"] or not again.get("deduplicated"):
        raise RuntimeError("A retry unexpectedly created a second job")
    draft = wait_for_job(client, job["id"], seconds, queue=services.queue)
    current = (
        client.post(services.sources + "/v1/check", json={"citation": citation})
        .raise_for_status()
        .json()
    )
    identical, decision = review(citation, current, draft)
    return {
        "ticket": ticket["id"],
        "route_status": candidate["status"],
        "job": job["id"],
        "retry_reused_job": True,
        "source": citation,
        "source_check": current["status"],
        "verbatim": identical,
        "decision": decision,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--create-ticket", action="store_true", help="Create one local ticket and queue one draft"
    )
    args = parser.parse_args()
    if not args.create_ticket:
        parser.error("Use --create-ticket with a disposable local stack")
    import httpx

    with httpx.Client(timeout=120, trust_env=False, follow_redirects=False) as client:
        print(json.dumps(run(client), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
