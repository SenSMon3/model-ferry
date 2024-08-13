"""Keep upstream errors and oversized or malformed responses out of client output."""

import json
from typing import Any

import httpx

MAX_JSON_BYTES = 8 * 1024 * 1024


class Failure(Exception):
    def __init__(self, code: str, status: int = 502, *, retry: bool = True):
        self.code = code
        self.status = status
        self.retry = retry
        super().__init__(code)


def check_status(response: httpx.Response) -> None:
    status = response.status_code
    if status == 200:
        return
    if status in (408, 429) or status >= 500:
        raise Failure("upstream_unavailable")
    if status in (400, 413, 415, 422):
        raise Failure("request_rejected", status, retry=False)
    # A bad key, model name or redirect should be fixed at the source.
    raise Failure("upstream_configuration", retry=False)


def parse_object(raw: bytes) -> dict[str, Any]:
    try:
        value = json.loads(raw.decode("utf-8"))
        if not isinstance(value, dict) or "error" in value:
            raise Failure("invalid_response")
        # Reject non-finite numbers and unpaired surrogates before an ASGI write.
        json.dumps(value, allow_nan=False, ensure_ascii=False).encode()
        return value
    except (ValueError, RecursionError) as exc:
        raise Failure("invalid_response") from exc


async def completion(response: httpx.Response, alias: str) -> dict[str, Any]:
    raw = bytearray()
    async for piece in response.aiter_bytes():
        if len(raw) + len(piece) > MAX_JSON_BYTES:
            raise Failure("response_too_large")
        raw.extend(piece)
    data = parse_object(bytes(raw))
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise Failure("invalid_response")
    for choice in choices:
        if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
            raise Failure("invalid_response")
        message = choice["message"]
        if not any(k in message for k in ("content", "refusal", "tool_calls", "function_call")):
            raise Failure("invalid_response")
    data["model"] = alias
    return data
