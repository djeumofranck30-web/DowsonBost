"""Runtime helpers so business modules do not depend on Streamlit.

The services in ``services/`` (LLM calls, CV extraction, matching, job search,
pipeline) run in three places: the Streamlit UI, the analysis worker thread or
process, and the FastAPI backend. This module gives them the two things they
used to take from Streamlit:

- ``cache_data`` / ``cache_resource``: Streamlit's caches when Streamlit is
  installed, otherwise a small in-process TTL cache.
- ``session_state()``: the user's Streamlit session during a UI rerun, and a
  per-thread dict everywhere else (worker, API, scripts, tests).
"""

from __future__ import annotations

import copy
import functools
import pickle
import threading
import time
from typing import Any, Callable

try:  # Streamlit is optional for the backend.
    import streamlit as _st
except ImportError:  # pragma: no cover - exercised only without Streamlit
    _st = None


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
                store[key] = (now, value)
            return copy.deepcopy(value) if copy_result else value

        wrapper.clear = store.clear  # type: ignore[attr-defined]
        return wrapper

    return decorator


def cache_data(*, ttl: float | None = None, show_spinner: bool = False) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Cache serializable results (``st.cache_data`` when available)."""
    if _st is not None:
        return _st.cache_data(ttl=ttl, show_spinner=show_spinner)
    return _memory_cache(ttl, copy_result=True)


def cache_resource(*, show_spinner: bool = False) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Cache shared objects such as API clients (``st.cache_resource`` when available)."""
    if _st is not None:
        return _st.cache_resource(show_spinner=show_spinner)
    return _memory_cache(None, copy_result=False)


class _LocalState(dict):
    """Dict that also allows ``state.key`` access, like ``st.session_state``."""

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


def _in_streamlit_run() -> bool:
    if _st is None:
        return False
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
    except ImportError:  # pragma: no cover - very old Streamlit
        return False
    return get_script_run_ctx(suppress_warning=True) is not None


def session_state() -> Any:
    """Per-user state: Streamlit's session in the UI, a per-thread dict elsewhere."""
    if _in_streamlit_run():
        return _st.session_state
    state = getattr(_thread_state, "state", None)
    if state is None:
        state = _LocalState()
        _thread_state.state = state
    return state


def request_headers() -> Any:
    """HTTP headers of the current UI request, or an empty dict outside Streamlit."""
    if not _in_streamlit_run():
        return {}
    try:
        return getattr(getattr(_st, "context", None), "headers", None) or {}
    except Exception:  # noqa: BLE001 - headers are optional
        return {}
