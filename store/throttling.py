"""Minimal cache-backed rate limiting — no new dependency, built on Django's
own cache framework. Uses a fixed-window counter per (key_prefix, client IP).

Note: the default cache backend (LocMemCache, since no CACHES setting is
configured) is per-process — it does NOT share counters across multiple
gunicorn workers/dynos. That's fine for a single-process dev/small deploy;
a real multi-worker production deployment should point CACHES at Redis or
Memcached so all workers see the same counters. See backend/store/README.md.
"""

import logging
from functools import wraps

from django.core.cache import cache
from django.http import JsonResponse

logger = logging.getLogger(__name__)


def _client_ip(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "unknown")


def rate_limit(key_prefix, limit, window_seconds):
    """Allow at most `limit` requests per `window_seconds` per client IP.
    Returns 429 (and logs the abuse) once the limit is exceeded within the
    current window; the counter resets when the window expires.
    """
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            cache_key = f"ratelimit:{key_prefix}:{_client_ip(request)}"

            # cache.add only succeeds if the key doesn't exist yet — that
            # call starts the window; every subsequent call in the same
            # window just increments the existing counter.
            added = cache.add(cache_key, 1, timeout=window_seconds)
            if not added:
                try:
                    count = cache.incr(cache_key)
                except ValueError:
                    # Counter expired between add() and incr() — treat as
                    # a fresh window rather than erroring.
                    cache.set(cache_key, 1, timeout=window_seconds)
                    count = 1
            else:
                count = 1

            if count > limit:
                logger.warning(
                    "Rate limit exceeded for %s from %s (count=%s, limit=%s)",
                    key_prefix, _client_ip(request), count, limit,
                )
                return JsonResponse(
                    {"error": "Too many requests. Please try again later."},
                    status=429,
                )

            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator
