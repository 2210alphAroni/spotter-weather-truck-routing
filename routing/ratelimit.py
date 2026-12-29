"""Simple in-memory per-IP rate limiter for the route/heatmap endpoints.

Deliberately dependency-free. Limits: state is per process (each gunicorn
worker counts separately) and resets on restart, so this is abuse
damping, not a hard quota. For a hard limit across instances, put a
shared limiter (Redis / API gateway / reverse proxy) in front; the
endpoint contract does not change.
"""

import threading
import time
from collections import deque

from django.conf import settings
from django.http import HttpRequest

WINDOW_SECONDS = 60.0

_lock = threading.Lock()
_hits: dict[str, deque[float]] = {}


def client_ip(request: HttpRequest) -> str:
    """Client IP from the socket only.

    X-Forwarded-For is intentionally not trusted here: without a known
    proxy stripping client-supplied values it is trivially spoofable and
    would let a caller evade the limiter. Behind a trusted proxy, key on
    the proxy-provided header instead.
    """
    return request.META.get("REMOTE_ADDR", "unknown")


def allow_request(request: HttpRequest) -> bool:
    """Return True if this client is within RATE_LIMIT_PER_MINUTE."""
    limit = getattr(settings, "RATE_LIMIT_PER_MINUTE", 60)
    if limit <= 0:
        return True
    now = time.monotonic()
    key = client_ip(request)
    with _lock:
        bucket = _hits.setdefault(key, deque())
        while bucket and now - bucket[0] >= WINDOW_SECONDS:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        # Bound memory: drop empty buckets occasionally.
        if len(_hits) > 10_000:
            for stale in [k for k, v in _hits.items() if not v]:
                del _hits[stale]
    return True


def reset() -> None:
    """Clear all counters (used by tests)."""
    with _lock:
        _hits.clear()
