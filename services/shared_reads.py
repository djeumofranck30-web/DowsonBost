"""Lists many people read at the same time, kept a short while in the memory of the process.

Only what is the same for everyone goes here: never put a user, a score or a journey in a key or a value.
What is kept is shared between requests: copy it before changing it.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from typing import Any

SHARED_SEC = 60
# Of all the lists together: about 60 MB.
MAX_ROWS = 40_000

_lists: OrderedDict[Hashable, tuple[float, list[Any]]] = OrderedDict()
_reading: dict[Hashable, threading.Lock] = {}
_lock = threading.Lock()


def clear_shared_lists() -> None:
    with _lock:
        _lists.clear()


def _kept(key: Hashable) -> list[Any] | None:
    with _lock:
        known = _lists.get(key)
        if known is None:
            return None
        if time.monotonic() - known[0] >= SHARED_SEC:
            del _lists[key]
            return None
        _lists.move_to_end(key)
        return known[1]


def _keep(key: Hashable, since: float, rows: list[Any]) -> None:
    with _lock:
        _lists[key] = (since, rows)
        _lists.move_to_end(key)
        total = sum(len(kept) for _, kept in _lists.values())
        while total > MAX_ROWS:
            total -= len(_lists.popitem(last=False)[1][1])


def shared_list(key: Hashable, read: Callable[[], list[Any]]) -> list[Any]:
    """The list of this key, read once by a single request while the others wait for it.

    An empty list is not kept: the database may just have failed to answer.
    """
    rows = _kept(key)
    if rows is not None:
        return rows
    with _lock:
        turn = _reading.setdefault(key, threading.Lock())
    with turn:
        try:
            rows = _kept(key)
            if rows is None:
                since = time.monotonic()
                rows = read()
                if rows:
                    _keep(key, since, rows)
            return rows
        finally:
            with _lock:
                _reading.pop(key, None)
