"""Tiny retry helper for flaky free-tier API calls (503 overload, 429 rate limits)."""
from __future__ import annotations

import time
from typing import Callable, TypeVar

T = TypeVar("T")


def with_retries(fn: Callable[[], T], tries: int = 3, wait: float = 20.0) -> T:
    last: Exception | None = None
    for i in range(tries):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - we want to retry on any API error
            last = e
            print(f"  retry {i + 1}/{tries}: {type(e).__name__}: {str(e)[:100]}")
            if i < tries - 1:
                time.sleep(wait * (i + 1))
    assert last is not None
    raise last