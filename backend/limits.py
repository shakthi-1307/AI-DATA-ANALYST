"""Limits how often a visitor can use the app. Counts are kept in memory."""

import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException


class Limiter:
    def __init__(self):
        self._times = defaultdict(deque)
        self._lock = Lock()

    def use(self, key: str, limit: int, seconds: int, message: str) -> None:
        now = time.monotonic()

        with self._lock:
            times = self._times[key]

            while times and times[0] <= now - seconds:
                times.popleft()

            if len(times) >= limit:
                wait = int(times[0] + seconds - now) + 1
                raise HTTPException(429, message, headers={"Retry-After": str(wait)})

            times.append(now)

    def forget_old(self, seconds: int = 86400) -> None:
        limit = time.monotonic() - seconds

        with self._lock:
            for key in [k for k, times in self._times.items() if not times or times[-1] < limit]:
                del self._times[key]


limiter = Limiter()
