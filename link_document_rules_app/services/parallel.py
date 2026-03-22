"""Паралельне виконання HTTP-задач (ThreadPoolExecutor)."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, List, Optional

from django.conf import settings


def _http_parallel_workers() -> int:
    try:
        w = int(getattr(settings, "SPS_HTTP_PARALLEL_WORKERS", 8))
    except (TypeError, ValueError):
        w = 8
    return max(1, w)


def map_parallel_ordered(
    func: Any,
    items: List[Any],
    *,
    max_workers: Optional[int] = None,
) -> List[Any]:
    """Виконати func(item) у ThreadPoolExecutor; результати в тому ж порядку, що items."""
    if not items:
        return []
    n = len(items)
    w = min(max_workers if max_workers is not None else _http_parallel_workers(), n)
    w = max(1, w)
    results: List[Any] = [None] * n
    with ThreadPoolExecutor(max_workers=w) as ex:
        future_to_i = {ex.submit(func, items[i]): i for i in range(n)}
        for fut in as_completed(future_to_i):
            i = future_to_i[fut]
            results[i] = fut.result()
    return results
