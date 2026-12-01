"""A per-person limit on searches and answers (NFR-10, #255).

A sliding window of one minute, kept in memory per process and keyed by the caller's `sub`.
A route asks `check` before it retrieves anything or calls a model; over the limit it answers
429 with `Retry-After`. Service principals have no person behind them and pass.
"""

import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import Depends, HTTPException

from app.config import Settings, get_settings
from app.identity import Principal, get_principal

WINDOW_S = 60.0
Kind = Literal["search", "answer"]


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def check(self, kind: Kind, sub: str, limit: int) -> int | None:
        """Count one call. Returns None when it fits, else the whole seconds to wait."""
        now = self._clock()
        with self._lock:
            hits = self._hits[(kind, sub)]
            while hits and now - hits[0] >= WINDOW_S:
                hits.popleft()
            if len(hits) >= limit:
                return max(1, math.ceil(WINDOW_S - (now - hits[0])))
            hits.append(now)
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


_limiter = RateLimiter()


def get_rate_limiter() -> RateLimiter:
    return _limiter


def _enforce(kind: Kind, limit_of: Callable[[Settings], int]):
    def dependency(
        principal: Annotated[Principal, Depends(get_principal)],
        settings: Annotated[Settings, Depends(get_settings)],
        limiter: Annotated[RateLimiter, Depends(get_rate_limiter)],
    ) -> None:
        if principal.is_service:
            return
        wait = limiter.check(kind, principal.sub, limit_of(settings))
        if wait is not None:
            raise HTTPException(
                status_code=429,
                detail={
                    "code": "rate_limited",
                    "message": f"Too many requests. Try again in {wait} seconds.",
                },
                headers={"Retry-After": str(wait)},
            )

    return dependency


limit_search = _enforce("search", lambda s: s.search_rate_per_minute)
limit_answer = _enforce("answer", lambda s: s.answer_rate_per_minute)
