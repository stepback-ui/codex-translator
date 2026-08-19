from __future__ import annotations

import threading
import time
from collections.abc import Callable


class ClientActivityRegistry:
    """Tracks active browser clients without persisting identifiable data."""

    def __init__(
        self,
        ttl_seconds: float = 90.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl_seconds = ttl_seconds
        self._clock = clock
        self._clients: dict[str, float] = {}
        self._ever_connected = False
        self._lock = threading.Lock()

    def heartbeat(self, client_id: str) -> None:
        with self._lock:
            self._clients[client_id] = self._clock()
            self._ever_connected = True

    def release(self, client_id: str) -> None:
        with self._lock:
            self._clients.pop(client_id, None)

    def snapshot(self) -> tuple[int, bool]:
        now = self._clock()
        with self._lock:
            expired = [
                client_id
                for client_id, last_seen in self._clients.items()
                if now - last_seen > self.ttl_seconds
            ]
            for client_id in expired:
                self._clients.pop(client_id, None)
            return len(self._clients), self._ever_connected
