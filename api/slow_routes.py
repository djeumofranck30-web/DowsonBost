"""Routes that wait for the AI, the network or a long computation.

FastAPI answers all the ordinary routes with 40 shared threads. A route that waits a minute for
the AI would keep one of them, and forty of these requests would stop the whole site. These routes
have their own threads: past the limit they wait for one another, and the other pages stay fast.
"""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable
from typing import Any

import anyio
import anyio.to_thread

# Each process of the API. They mostly wait: they cost little.
WAITING_THREADS = 60
# These keep a processor busy: more at once would only slow each other down.
COMPUTING_THREADS = 2

_limiters: dict[str, anyio.CapacityLimiter] = {}


def _in_own_threads(name: str, threads: int, route: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(route)
    async def answer(*args: Any, **kwargs: Any) -> Any:
        limiter = _limiters.get(name)
        if limiter is None:
            limiter = _limiters[name] = anyio.CapacityLimiter(threads)
        return await anyio.to_thread.run_sync(functools.partial(route, *args, **kwargs), limiter=limiter)

    # FastAPI reads the parameters here: their types belong to the module of the route.
    answer.__signature__ = inspect.signature(route, eval_str=True)  # type: ignore[attr-defined]
    return answer


def waits(route: Callable[..., Any]) -> Callable[..., Any]:
    """For a route that asks the AI or another site."""
    return _in_own_threads("waiting", WAITING_THREADS, route)


def computes(route: Callable[..., Any]) -> Callable[..., Any]:
    """For a route that compares many candidates."""
    return _in_own_threads("computing", COMPUTING_THREADS, route)
