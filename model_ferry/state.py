"""Worker-local admission. Check and increment run without an await on one event loop."""

import math
import time
from dataclasses import dataclass

from .config import Route


@dataclass(frozen=True)
class Permit:
    generation: int
    probe: bool


@dataclass
class RouteState:
    route: Route
    inflight: int = 0
    admitted: int = 0
    busy: int = 0
    skipped: int = 0
    generation: int = 0
    failures: int = 0
    open_until: float = 0.0
    probing: bool = False

    def enter(self) -> Permit | None:
        if self.probing or time.monotonic() < self.open_until:
            self.skipped += 1
            return None
        if self.inflight >= self.route.max_inflight:
            self.busy += 1
            return None
        self.probing = bool(self.open_until)
        self.inflight += 1
        self.admitted += 1
        return Permit(self.generation, self.probing)

    def leave(self, permit: Permit, healthy: bool | None) -> None:
        self.inflight -= 1
        # A slow success from before a trip cannot overrule the recovery probe.
        if permit.generation != self.generation:
            return
        if permit.probe:
            self.probing = False
        if healthy is None:
            return
        if healthy:
            self.failures = 0
            self.open_until = 0.0
            return
        self.failures += 1
        if permit.probe or self.failures >= self.route.failure_limit:
            self.generation += 1
            self.open_until = time.monotonic() + self.route.cooldown_s

    def retry_after(self) -> int:
        return max(1, math.ceil(self.open_until - time.monotonic()))

    def circuit(self) -> str:
        if not self.open_until:
            return "closed"
        if time.monotonic() < self.open_until:
            return "open"
        return "half_open"

    def snapshot(self) -> dict:
        return {
            "name": self.route.name,
            "alias": self.route.alias,
            "inflight": self.inflight,
            "limit": self.route.max_inflight,
            "admitted": self.admitted,
            "busy": self.busy,
            "circuit": self.circuit(),
            "failures": self.failures,
            "skipped": self.skipped,
            "probing": self.probing,
        }
