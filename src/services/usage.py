"""Per-thread AI token accounting.

``APIClient.create_message`` reports every provider response here; whoever
opened a :func:`meter` on the same thread (a background job, a test) gets the
totals.  Work that never calls a provider therefore costs exactly 0 tokens.
"""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Dict, Iterator, List, Optional

_local = threading.local()


def empty() -> Dict[str, int]:
    return {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "calls": 0}


@contextmanager
def meter(totals: Optional[Dict[str, int]] = None) -> Iterator[Dict[str, int]]:
    totals = totals if totals is not None else empty()
    stack: List[Dict[str, int]] = getattr(_local, "stack", [])
    _local.stack = stack + [totals]
    try:
        yield totals
    finally:
        _local.stack = stack


def record(input_tokens: Optional[int], output_tokens: Optional[int]) -> None:
    for totals in getattr(_local, "stack", []):
        totals["input_tokens"] += int(input_tokens or 0)
        totals["output_tokens"] += int(output_tokens or 0)
        totals["total_tokens"] = totals["input_tokens"] + totals["output_tokens"]
        totals["calls"] += 1


def add(a: Optional[Dict[str, int]], b: Optional[Dict[str, int]]) -> Dict[str, int]:
    out = empty()
    for part in (a or {}, b or {}):
        for key in out:
            out[key] += int(part.get(key, 0) or 0)
    return out
