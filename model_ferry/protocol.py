"""The request envelope is stable. Provider-specific generation options pass through."""

import json
from typing import Any, Self

from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator


class Message(BaseModel):
    model_config = ConfigDict(extra="allow")
    role: str = Field(min_length=1)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    model: str = Field(min_length=1)
    messages: list[Message] = Field(min_length=1)
    stream: StrictBool = False

    @model_validator(mode="after")
    def check_extensions(self) -> Self:
        # Extras can contain non-finite floats or lone surrogates accepted by json.loads.
        try:
            json.dumps(self.model_dump(), ensure_ascii=False, allow_nan=False).encode()
        except (ValueError, RecursionError) as exc:
            raise ValueError("Invalid provider option") from exc
        return self

    def for_model(self, tag: str) -> dict[str, Any]:
        return {**self.model_dump(), "model": tag}


def error(status: int, code: str, message: str) -> JSONResponse:
    kind = "invalid_request_error" if 400 <= status < 500 else "server_error"
    return JSONResponse(
        {"error": {"message": message, "code": code, "type": kind, "param": None}},
        status_code=status,
    )
