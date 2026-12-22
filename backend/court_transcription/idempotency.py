from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Any, Protocol

VALID_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


class IdempotencyError(Exception):
    """Base error for idempotency handling."""


class InvalidIdempotencyKeyError(IdempotencyError):
    """Raised when the Idempotency-Key header is malformed."""


class IdempotencyConflictError(IdempotencyError):
    """Raised when an Idempotency-Key is in flight or reused with a different payload."""


@dataclass(frozen=True)
class IdempotencyEntry:
    key: str
    fingerprint: str
    status_code: int
    body: Any
    created_at: float
    in_progress: bool = False


class IdempotencyStore(Protocol):
    """Interface for idempotency state backends (in-memory, Redis, DynamoDB, etc.)."""

    def acquire(self, scope_key: str, fingerprint: str) -> tuple[str, IdempotencyEntry | None]:
        """Attempt to claim an idempotency key.

        Returns ("acquired", None) if the caller should execute the operation,
        or ("replay", entry) if a completed response is already cached.
        Raises IdempotencyConflictError on in-flight duplicates or payload mismatch.
        """

    def complete(self, scope_key: str, fingerprint: str, status_code: int, body: Any) -> None:
        """Persist the completed response for future idempotent replays."""

    def release(self, scope_key: str) -> None:
        """Release an in-progress reservation when an operation fails before completion."""


class InMemoryIdempotencyStore:
    """Thread-safe, TTL-bounded in-memory IdempotencyStore."""

    def __init__(self, ttl_seconds: int = 86_400, max_entries: int = 10_000) -> None:
        self._ttl_seconds = max(1, ttl_seconds)
        self._max_entries = max(10, max_entries)
        self._entries: dict[str, IdempotencyEntry] = {}
        self._lock = Lock()

    def _evict_expired(self, now: float) -> None:
        expired = [
            k for k, v in self._entries.items()
            if not v.in_progress and (now - v.created_at) >= self._ttl_seconds
        ]
        for k in expired:
            self._entries.pop(k, None)

        if len(self._entries) > self._max_entries:
            completed = sorted(
                ((k, v.created_at) for k, v in self._entries.items() if not v.in_progress),
                key=lambda item: item[1],
            )
            overflow = len(self._entries) - self._max_entries
            for k, _ in completed[:overflow]:
                self._entries.pop(k, None)

    def acquire(self, scope_key: str, fingerprint: str) -> tuple[str, IdempotencyEntry | None]:
        now = monotonic()
        with self._lock:
            self._evict_expired(now)
            existing = self._entries.get(scope_key)
            if existing is not None:
                if existing.in_progress:
                    raise IdempotencyConflictError(
                        "A request with this Idempotency-Key is currently in progress."
                    )
                if existing.fingerprint != fingerprint:
                    raise IdempotencyConflictError(
                        "Idempotency-Key was already used with a different request payload."
                    )
                return "replay", existing

            self._entries[scope_key] = IdempotencyEntry(
                key=scope_key,
                fingerprint=fingerprint,
                status_code=0,
                body=None,
                created_at=now,
                in_progress=True,
            )
            return "acquired", None

    def complete(self, scope_key: str, fingerprint: str, status_code: int, body: Any) -> None:
        now = monotonic()
        with self._lock:
            self._entries[scope_key] = IdempotencyEntry(
                key=scope_key,
                fingerprint=fingerprint,
                status_code=status_code,
                body=body,
                created_at=now,
                in_progress=False,
            )

    def release(self, scope_key: str) -> None:
        with self._lock:
            existing = self._entries.get(scope_key)
            if existing is not None and existing.in_progress:
                self._entries.pop(scope_key, None)


def validate_idempotency_key(raw: str | None) -> str | None:
    if raw is None:
        return None
    key = raw.strip()
    if not key:
        raise InvalidIdempotencyKeyError("Idempotency-Key header cannot be empty.")
    if not VALID_IDEMPOTENCY_KEY.fullmatch(key):
        raise InvalidIdempotencyKeyError(
            "Idempotency-Key must be 1-128 characters using letters, digits, '.', '_', ':', or '-'."
        )
    return key


def compute_request_fingerprint(method: str, path: str, user_scope: str, payload: Any) -> str:
    canonical = json.dumps(
        {
            "method": method.upper(),
            "path": path,
            "user": user_scope,
            "payload": payload,
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

