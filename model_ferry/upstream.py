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


def _check_call(call: object, *, partial: bool, payload: str) -> None:
    # Argument strings can span many deltas. Their JSON belongs to the tool consumer.
    if not isinstance(call, dict):
        raise Failure("invalid_response")
    for field in ("name", payload):
        if call.get(field) is not None and not isinstance(call[field], str):
            raise Failure("invalid_response")
    if not partial and (not call.get("name") or not isinstance(call.get(payload), str)):
        raise Failure("invalid_response")


def check_message(message: dict, *, partial: bool) -> None:
    """Validate known response fields without requiring a complete message in each delta."""
    role = message.get("role")
    if role is not None and (not isinstance(role, str) or not role.strip()):
        raise Failure("invalid_response")
    for field in ("content", "refusal", "reasoning_content", "thinking"):
        if message.get(field) is not None and not isinstance(message[field], str):
            raise Failure("invalid_response")
    if message.get("function_call") is not None:
        _check_call(message["function_call"], partial=partial, payload="arguments")
    calls = message.get("tool_calls")
    if calls is None:
        return
    if not isinstance(calls, list):
        raise Failure("invalid_response")
    for call in calls:
        if not isinstance(call, dict) or not call:
            raise Failure("invalid_response")
        for field in ("id", "type"):
            if call.get(field) is not None and not isinstance(call[field], str):
                raise Failure("invalid_response")
        if "index" in call and (type(call["index"]) is not int or call["index"] < 0):
            raise Failure("invalid_response")
        if call.get("function") is not None:
            _check_call(call["function"], partial=partial, payload="arguments")
        elif call.get("custom") is not None:
            _check_call(call["custom"], partial=partial, payload="input")
        elif not partial or not any(k in call for k in ("index", "id", "type")):
            raise Failure("invalid_response")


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
        check_message(message, partial=False)
        finish = choice.get("finish_reason")
        if finish is not None and not isinstance(finish, str):
            raise Failure("invalid_response")
        if (
            message.get("content") is None
            and not message.get("refusal")
            and not message.get("tool_calls")
            and not message.get("function_call")
            and not isinstance(message.get("audio"), dict)
            and finish != "content_filter"
        ):
            raise Failure("invalid_response")
    data["model"] = alias
    return data
