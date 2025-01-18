"""Worker-local admission. Check and increment run without an await on one event loop."""

from dataclasses import dataclass

from .config import Route


@dataclass
class RouteState:
    route: Route
    inflight: int = 0
    admitted: int = 0
    busy: int = 0

    def enter(self) -> bool:
        if self.inflight >= self.route.max_inflight:
            self.busy += 1
            return False
        self.inflight += 1
        self.admitted += 1
        return True

    def leave(self) -> None:
        self.inflight -= 1

    def snapshot(self) -> dict:
        return {
            "name": self.route.name,
            "alias": self.route.alias,
            "inflight": self.inflight,
            "limit": self.route.max_inflight,
            "admitted": self.admitted,
            "busy": self.busy,
        }
