"""Runtime helpers shared by the API, the analysis worker and the scripts.

- ``cache_data`` / ``cache_resource``: a small in-process TTL cache.
- ``session_state()``: a per-thread dict for transient state of one analysis
  (active LLM provider, quota flags, notices).
"""

from __future__ import annotations

import copy
import functools
import pickle
import threading
import time
from typing import Any, Callable


def _cache_key(args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
    try:
        return pickle.dumps((args, sorted(kwargs.items())))
    except Exception:  # noqa: BLE001 - unpicklable args fall back to repr
        return repr((args, sorted(kwargs.items())))


def _memory_cache(ttl: float | None, *, copy_result: bool) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        store: dict[Any, tuple[float, Any]] = {}
        lock = threading.Lock()

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            key = _cache_key(args, kwargs)
            now = time.monotonic()
            with lock:
                hit = store.get(key)
            if hit is not None and (ttl is None or now - hit[0] < ttl):
                return copy.deepcopy(hit[1]) if copy_result else hit[1]
            value = func(*args, **kwargs)
            with lock:
                if ttl is not None:
                    # The worker runs for weeks: drop expired entries.
                    for old in [k for k, (at, _v) in store.items() if now - at >= ttl]:
                        del store[old]
                store[key] = (now, value)
            return copy.deepcopy(value) if copy_result else value

        wrapper.clear = store.clear  # type: ignore[attr-defined]
        return wrapper

    return decorator


def cache_data(*, ttl: float | None = None, show_spinner: bool = False) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Cache serializable results; each hit returns a copy."""
    del show_spinner
    return _memory_cache(ttl, copy_result=True)


def cache_resource(*, show_spinner: bool = False) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Cache shared objects such as API clients."""
    del show_spinner
    return _memory_cache(None, copy_result=False)


class _LocalState(dict):
    """Dict that also allows ``state.key`` access."""

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name: str, value: Any) -> None:
        self[name] = value

    def __delattr__(self, name: str) -> None:
        self.pop(name, None)


_thread_state = threading.local()


def session_state() -> Any:
    """Per-thread state dict for the current analysis."""
    state = getattr(_thread_state, "state", None)
    if state is None:
        state = _LocalState()
        _thread_state.state = state
    return state
