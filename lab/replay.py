"""Run a client, the gateway and two synthetic providers on loopback."""

import argparse
import asyncio
import json
import time
from contextlib import AsyncExitStack
from pathlib import Path

import httpx

from model_ferry.app import create_app
from model_ferry.config import Route, Settings

from .loopback import serve
from .provider import PATH, SCENARIOS, provider

BUDGET_MS = 250
BODY = {
    "model": "local-chat",
    "messages": [{"role": "user", "content": "Which pier is open?"}],
    "stream": True,
    "stream_options": {"include_usage": True},
}


async def run(scenario: str) -> dict:
    events: list[dict] = []
    started = time.monotonic()

    def record(lane: str, kind: str, detail: str):
        ms = round((time.monotonic() - started) * 1000, 2)
        events.append({"ms": ms, "lane": lane, "kind": kind, "detail": detail})

    async with AsyncExitStack() as stack:
        routes = []
        for name in ("primary", "backup"):
            upstream = await stack.enter_async_context(serve(provider(name, scenario, record)))
            routes.append(
                Route(
                    name=name,
                    model=name,
                    base_url=f"{upstream}/v1",
                    first_token_s=BUDGET_MS / 1000 if name == "primary" else 2,
                )
            )
        gateway = await stack.enter_async_context(serve(create_app(Settings(routes=tuple(routes)))))
        client = await stack.enter_async_context(
            httpx.AsyncClient(base_url=gateway, trust_env=False, timeout=4)
        )
        started = time.monotonic()
        record("client", "send", "POST /v1/chat/completions")
        async with client.stream("POST", PATH, json=BODY) as response:
            response.raise_for_status()
            route = response.headers["x-ferry-route"]
            attempts = int(response.headers["x-ferry-attempts"])
            record("client", "headers", f"HTTP {response.status_code} via {route}")
            async for line in response.aiter_lines():
                if not line.startswith("data: "):
                    continue
                payload = line[6:]
                if payload == "[DONE]":
                    record("client", "done", "[DONE]")
                    continue
                data = json.loads(payload)
                if "error" in data:
                    record("client", "error", data["error"]["code"])
                    continue
                if data.get("model") != BODY["model"]:
                    raise RuntimeError("Gateway leaked a provider model name")
                if data.get("usage"):
                    record("client", "usage", f"{data['usage']['total_tokens']} fixture tokens")
                for choice in data["choices"]:
                    delta = choice["delta"]
                    if delta.get("content"):
                        record("client", "token", delta["content"])
                    elif delta.get("role"):
                        record("client", "role", "Received the selected role")
        status = (await client.get("/status")).json()["routes"]
        if any(r["inflight"] for r in status):
            raise RuntimeError("An upstream slot was not released")

    result = {
        "id": scenario,
        "budgetMs": BUDGET_MS,
        "route": route,
        "attempts": attempts,
        "http": response.status_code,
        "events": events,
    }
    verify(result)
    return result


def verify(result: dict) -> None:
    """Check decisions, independent of machine speed and scheduling jitter."""
    scenario = result["id"]
    client = [event for event in result["events"] if event["lane"] == "client"]
    text = "".join(event["detail"] for event in client if event["kind"] == "token")
    fallback = scenario in {"slow", "invalid"}
    expected_text = "Pier 07 is open." if fallback else "Pier 04 is open."
    if scenario == "broken":
        expected_text = "Pier"
    expected_route = "backup" if fallback else "primary"
    expected_end = "error" if scenario == "broken" else "done"
    opens = [e["lane"] for e in result["events"] if e["kind"] == "open"]
    if (
        text != expected_text
        or result["route"] != expected_route
        or result["attempts"] != 1 + int(fallback)
        or client[-1]["kind"] != expected_end
        or sum(e["kind"] == "role" for e in client) != 1
        or opens != (["primary", "backup"] if fallback else ["primary"])
    ):
        raise RuntimeError(f"Unexpected response for {scenario}: {result}")


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", type=Path, help="Write the static demo's JavaScript trace file")
    args = parser.parse_args()
    reports = []
    for scenario in SCENARIOS:
        result = await run(scenario)
        reports.append(result)
        last = next(e for e in reversed(result["events"]) if e["lane"] == "client")
        print(
            f"{scenario:8}  {result['route']:7}  {result['attempts']} call(s)  "
            f"{last['ms']:7.2f} ms  {last['detail']}"
        )
    if args.write:
        data = json.dumps(reports, indent=2)
        args.write.write_text(f"window.FERRY_TRACES = {data};\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    asyncio.run(main())
