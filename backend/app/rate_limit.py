"""Rate limit en memoria por clave (IP), con ventana deslizante."""

import threading
import time
from collections import deque
from collections.abc import Callable


class RateLimiter:
    # shortcut: en memoria y por proceso; con varias réplicas o workers, pasar a Redis.
    def __init__(
        self, limit: int, window_seconds: float = 60, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.limit, self.window, self.clock = limit, window_seconds, clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> float | None:
        """Registra un pedido. None si se permite; si no, segundos hasta poder reintentar."""
        now = self.clock()
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return hits[0] + self.window - now
            hits.append(now)
            return None
