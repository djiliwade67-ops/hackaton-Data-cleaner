"""Rate limiting en mémoire (processus unique) et verrouillage anti-brute-force.

Pour un déploiement multi-workers / multi-conteneurs, remplacer le stockage
en mémoire par un backend partagé (ex. Redis).
"""

from __future__ import annotations

import math
import time
from collections import deque
from threading import Lock


class SlidingWindowRateLimiter:
    """Limite les requêtes par clé dans une fenêtre glissante en secondes."""

    def __init__(self, max_requests: int, window_seconds: int, max_keys: int = 10_000):
        self.max_requests = max(1, int(max_requests))
        self.window_seconds = max(1, int(window_seconds))
        self.max_keys = max(100, int(max_keys))
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def allow(self, key: str) -> tuple[bool, int]:
        """Retourne `(autorise, retry_after_seconds)`."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            if key not in self._hits and len(self._hits) >= self.max_keys:
                self._prune(cutoff)
            bucket = self._hits.get(key)
            if bucket is None:
                bucket = deque()
                self._hits[key] = bucket
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, math.ceil(self.window_seconds - (now - bucket[0])))
                return False, retry_after
            bucket.append(now)
            return True, 0

    def _prune(self, cutoff: float) -> None:
        empty = [k for k, q in self._hits.items() if not q or q[-1] <= cutoff]
        for k in empty:
            self._hits.pop(k, None)
        while len(self._hits) >= self.max_keys:
            self._hits.pop(next(iter(self._hits)), None)


class LoginFailureTracker:
    """Verrouillage temporaire progressif après échecs répétés de connexion."""

    def __init__(self, max_failures: int = 5, window_seconds: int = 300, lockout_seconds: int = 300):
        self.max_failures = max(1, int(max_failures))
        self.window_seconds = max(1, int(window_seconds))
        self.lockout_seconds = max(1, int(lockout_seconds))
        self._failures: dict[str, deque[float]] = {}
        self._locked_until: dict[str, float] = {}
        self._lock = Lock()

    def is_locked(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            until = self._locked_until.get(key)
            if until is None:
                return False, 0
            if now >= until:
                self._locked_until.pop(key, None)
                return False, 0
            return True, max(1, math.ceil(until - now))

    def record_failure(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._failures.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            bucket.append(now)
            if len(bucket) >= self.max_failures:
                self._locked_until[key] = now + self.lockout_seconds
                bucket.clear()

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
            self._locked_until.pop(key, None)
