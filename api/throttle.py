"""Limits on refused logins, sign-ups, password resets and CVs read by the AI.

Kept in memory: the API runs as a single process, and an attack must not wake
or fill the database.
"""

from __future__ import annotations

import ipaddress
import math
import re
import threading
import time
from collections.abc import Callable

from fastapi import HTTPException, Request, status

from constants import (
    CV_PREFILL_MAX_PER_USER,
    CV_PREFILL_MAX_TOTAL,
    CV_PREFILL_WINDOW_SECONDS,
    LOGIN_MAX_FAILURES_PER_ACCOUNT,
    LOGIN_MAX_FAILURES_PER_IP,
    LOGIN_WINDOW_SECONDS,
    OFFER_VIEW_WINDOW_SECONDS,
    PUBLIC_FORM_MAX_PER_IP,
    REPORT_MAX_PER_IP,
)
from i18n import t

_lock = threading.Lock()
_failures: dict[str, list[float]] = {}
_cv_readings: list[tuple[float, int]] = []
_public_forms: list[tuple[float, str]] = []
# (visitor, "offer" or "company", its number) -> time of the view that was counted, oldest first.
_views: dict[tuple[str, str, int], float] = {}
_ROBOT = re.compile(r"bot|crawl|spider|slurp|preview|headless|externalhit", re.IGNORECASE)


def client_ip(request: Request) -> str:
    """Address of the visitor. Behind Caddy, the last X-Forwarded-For entry is the one it wrote."""
    peer = request.client.host if request.client else ""
    try:
        behind_proxy = ipaddress.ip_address(peer).is_private
    except ValueError:
        behind_proxy = False
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
    return forwarded if behind_proxy and forwarded else peer


class LoginAttempt:
    """Counted as refused from the start, so parallel guesses cannot slip through."""

    def __init__(self, request: Request, email: str, area: str = "user") -> None:
        ip = client_ip(request)
        account = f"{area}:{ip}:{email.strip().lower()}"
        limits = {account: LOGIN_MAX_FAILURES_PER_ACCOUNT, ip: LOGIN_MAX_FAILURES_PER_IP}
        self._account, self._ip, self._at = account, ip, time.monotonic()
        with _lock:
            for key in [k for k, times in _failures.items() if self._expired(times[-1])]:
                del _failures[key]
            for key, limit in limits.items():
                recent = [at for at in _failures.get(key, []) if not self._expired(at)]
                if len(recent) >= limit:
                    wait = LOGIN_WINDOW_SECONDS - (self._at - recent[0])
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=t("auth.login.too_many", minutes=max(1, math.ceil(wait / 60))),
                    )
            for key in limits:
                recent = [at for at in _failures.get(key, []) if not self._expired(at)]
                _failures[key] = [*recent, self._at]

    def _expired(self, at: float) -> bool:
        return self._at - at >= LOGIN_WINDOW_SECONDS

    def accepted(self) -> None:
        """Logged in: forget this account's failures and this attempt."""
        with _lock:
            _failures.pop(self._account, None)
            left = [at for at in _failures.get(self._ip, []) if at != self._at]
            if left:
                _failures[self._ip] = left
            else:
                _failures.pop(self._ip, None)


def check_public_form_limit(request: Request) -> None:
    """Sign-up and password reset: each one creates an account or sends an e-mail."""
    _count_form(client_ip(request), PUBLIC_FORM_MAX_PER_IP)


def check_report_limit(request: Request) -> None:
    _count_form(f"report:{client_ip(request)}", REPORT_MAX_PER_IP)


def _count_form(visitor: str, limit: int) -> None:
    now = time.monotonic()
    with _lock:
        _public_forms[:] = [r for r in _public_forms if now - r[0] < LOGIN_WINDOW_SECONDS]
        own = [at for at, sender in _public_forms if sender == visitor]
        if len(own) >= limit:
            wait = LOGIN_WINDOW_SECONDS - (now - own[0])
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=t("auth.login.too_many", minutes=max(1, math.ceil(wait / 60))),
            )
        _public_forms.append((now, visitor))


def count_view(request: Request, kind: str, number: int, add: Callable[[int], None]) -> None:
    """Adds a view to an open offer or to a company page: not for robots, nor for a visitor who comes back soon.

    The address stays in memory for the window; the database only keeps a number.
    """
    if _ROBOT.search(request.headers.get("user-agent", "")):
        return
    key, now = (client_ip(request), kind, int(number)), time.monotonic()
    with _lock:
        while _views:
            oldest = next(iter(_views))
            if now - _views[oldest] < OFFER_VIEW_WINDOW_SECONDS:
                break
            del _views[oldest]
        if key in _views:
            return
        _views[key] = now
    add(number)


def check_cv_reading_limit(user_id: int) -> None:
    """Refuse with 429 past the limit of this candidate, or of all candidates together."""
    now = time.monotonic()
    with _lock:
        _cv_readings[:] = [r for r in _cv_readings if now - r[0] < CV_PREFILL_WINDOW_SECONDS]
        own = sum(1 for _at, reader in _cv_readings if reader == user_id)
        if own >= CV_PREFILL_MAX_PER_USER or len(_cv_readings) >= CV_PREFILL_MAX_TOTAL:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=t("api.background.too_many_readings")
            )
        _cv_readings.append((now, user_id))


def reset_login_attempts() -> None:
    with _lock:
        _failures.clear()
        _cv_readings.clear()
        _public_forms.clear()
        _views.clear()
