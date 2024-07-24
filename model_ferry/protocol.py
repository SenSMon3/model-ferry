"""The request envelope is stable. Provider-specific generation options pass through."""

from typing import Any

from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool


class Message(BaseModel):
    model_config = ConfigDict(extra="allow")
    role: str = Field(min_length=1)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    model: str = Field(min_length=1)
    messages: list[Message] = Field(min_length=1)
    stream: StrictBool = False

    def for_model(self, tag: str) -> dict[str, Any]:
        return {**self.model_dump(), "model": tag}


def error(status: int, code: str, message: str) -> JSONResponse:
    kind = "invalid_request_error" if 400 <= status < 500 else "server_error"
    return JSONResponse(
        {"error": {"message": message, "code": code, "type": kind, "param": None}},
        status_code=status,
    )
