"""Ordered routes. Credentials live in the process environment, never in TOML."""

import os
import tomllib
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

Label = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,95}$")]
Seconds = Annotated[float, Field(gt=0, le=3600, allow_inf_nan=False)]


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True, strict=True)

    name: Label
    alias: Label = "local-chat"
    base_url: str
    model: str = Field(min_length=1, max_length=256)
    api_key_env: str | None = Field(default=None, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    max_inflight: int = Field(default=2, ge=1, le=1024)
    first_token_s: Seconds = 120
    idle_s: Seconds = 60
    response_s: Seconds = 240
    cleanup_s: Seconds = 2
    failure_limit: int = Field(default=3, ge=1, le=1000)
    cooldown_s: Seconds = 30

    @field_validator("base_url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        parts = urlsplit(value)
        if (
            parts.scheme not in {"http", "https"}
            or not parts.hostname
            or parts.username is not None
            or parts.port == 0
            or "?" in value
            or "#" in value
            or "\\" in value
            or any(char.isspace() for char in value)
            or not parts.path.rstrip("/").endswith("/v1")
        ):
            raise ValueError("expected an HTTP(S) base URL ending in /v1 without credentials")
        return value.rstrip("/")


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    routes: tuple[Route, ...] = Field(min_length=1)

    @field_validator("routes")
    @classmethod
    def unique_names(cls, routes: tuple[Route, ...]) -> tuple[Route, ...]:
        if len({r.name for r in routes}) != len(routes):
            raise ValueError("give each route a unique name")
        return routes


def load_settings(path: Path | None = None) -> Settings:
    if path is not None:
        with path.open("rb") as file:
            return Settings.model_validate(tomllib.load(file))
    return Settings(
        routes=(
            Route(
                name="ollama",
                base_url=os.getenv("FERRY_BASE_URL", "http://127.0.0.1:11434/v1"),
                model=os.getenv("FERRY_MODEL", "qwen3:8b"),
            ),
        )
    )
