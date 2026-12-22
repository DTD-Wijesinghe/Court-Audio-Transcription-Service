from __future__ import annotations

from collections import defaultdict, deque
from threading import Lock
from time import monotonic


class InMemoryRateLimiter:
    """Small per-process limiter for the single-instance API deployment.

    Production deployments with multiple API replicas should put this state in
    a shared store such as Redis. The limiter still protects this process from
    bursts and accidental request storms.
    """

    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        allowed, retry_after, _ = self.check_quota(key, limit, window_seconds)
        return allowed, retry_after

    def check_quota(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int, int]:
        now = monotonic()
        cutoff = now - window_seconds
        with self._lock:
            events = self._events[key]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                retry_after = max(1, int(events[0] + window_seconds - now) + 1)
                return False, retry_after, 0
            events.append(now)
            remaining = max(0, limit - len(events))

            # Bound memory if a caller sends many unique identifiers.
            if len(self._events) > 10_000:
                expired = [name for name, values in self._events.items() if not values or values[-1] <= cutoff]
                for name in expired[:2_000]:
                    self._events.pop(name, None)
            return True, 0, remaining


def request_client_key(request) -> str:
    client = getattr(request, "client", None)
    host = getattr(client, "host", None)
    return str(host or "unknown")[:128]
