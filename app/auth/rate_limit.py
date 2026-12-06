"""Thread-safe sliding-window rate limiter for authentication and invitation endpoints."""

import threading
import time
from collections import deque
from typing import Deque, Dict, Tuple
from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._lock = threading.Lock()
        self._buckets: Dict[str, Deque[float]] = {}

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            dq = self._buckets.setdefault(key, deque())
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= self.max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please wait before trying again.",
                )
            dq.append(now)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


login_rate_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60)
invite_status_rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)
invite_accept_rate_limiter = SlidingWindowRateLimiter(max_requests=10, window_seconds=60)
invite_create_rate_limiter = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)


def client_ip_from_request(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"
