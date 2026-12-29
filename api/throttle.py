"""Limits on refused logins, sign-ups, password resets and CVs read by the AI.

Counted in a small file in memory that all the processes of the API share
(``API_LIMITS_FILE``, set by scripts/run_api.py), or inside the process when it is alone.
Not in the database: an attack must not wake it or fill it.

With several machines (``API_LIMITS_SHARED=1``), they are counted in PostgreSQL after all: a limit
counted by each machine would be as many times looser. The senders are written there as a keyed
fingerprint, never an address nor an e-mail.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import math
import os
import re
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from fastapi import HTTPException, Request, status

from config import get_jwt_secret
from constants import (
    CV_PREFILL_MAX_PER_USER,
    CV_PREFILL_MAX_TOTAL,
    CV_PREFILL_WINDOW_SECONDS,
    LOGIN_KNOWN_PLACE_SECONDS,
    LOGIN_MAX_FAILURES_EVERYWHERE,
    LOGIN_MAX_FAILURES_PER_ACCOUNT,
    LOGIN_MAX_FAILURES_PER_IP,
    LOGIN_WINDOW_SECONDS,
    OFFER_VIEW_WINDOW_SECONDS,
    PUBLIC_FORM_MAX_PER_IP,
    PUBLIC_SEARCH_MAX_PER_IP,
    REPORT_MAX_PER_IP,
)
from database import connect, database_backend
from i18n import t

LIMITS_FILE_VARIABLE = "API_LIMITS_FILE"
LIMITS_SHARED_VARIABLE = "API_LIMITS_SHARED"
_LIMITS_LOCK_ID = 7305  # with the one of ``database.lock_schema_changes``
# What is counted, one row each time.
_LOGIN, _KNOWN_PLACE, _CV_READING, _FORM, _VIEW, _SOFTWARE = "login", "place", "cv", "form", "view", "software"
_PRACTICE, _AGREEMENT, _PARENT = "practice", "agreement", "parent"
SOFTWARE_MAX_PER_MINUTE = 120
MAX_PRACTICES_A_DAY = 10
MAX_AGREEMENTS_A_DAY = 15
MAX_PARENT_MAILS_A_DAY = 3

_lock = threading.Lock()
_store: sqlite3.Connection | None = None
_shared_table_ready = False


def _open_store() -> sqlite3.Connection:
    path = os.getenv(LIMITS_FILE_VARIABLE, "").strip() or ":memory:"
    store = sqlite3.connect(path, timeout=10, isolation_level=None, check_same_thread=False)
    # Lost at each start anyway: nothing to write safely.
    store.execute("PRAGMA synchronous = OFF")
    store.execute("PRAGMA journal_mode = MEMORY")
    # "at" is the clock of the machine: the same one in every process.
    store.execute("CREATE TABLE IF NOT EXISTS hits (kind TEXT, sender TEXT, at REAL)")
    store.execute("CREATE INDEX IF NOT EXISTS hits_by_sender ON hits (kind, sender, at)")
    store.execute("CREATE INDEX IF NOT EXISTS hits_by_time ON hits (kind, at)")
    return store


def _shared() -> bool:
    return os.getenv(LIMITS_SHARED_VARIABLE, "").strip() == "1" and database_backend() == "postgres"


def _now() -> float:
    # The clock that never goes back starts with each machine: useless between two of them.
    return time.time() if _shared() else time.monotonic()


class _SharedStore:
    """The same table in PostgreSQL, for several machines."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def execute(self, sql: str, values: tuple[Any, ...] = ()) -> Any:
        from psycopg.rows import tuple_row

        if "sender" in sql:  # always the second value
            values = (values[0], _fingerprint(values[1]), *values[2:])
        rows = self._conn.execute(re.sub(r"\bhits\b", "api_limits", sql).replace("?", "%s"), values)
        rows.row_factory = tuple_row
        return rows


def _fingerprint(sender: str) -> str:
    return hmac.new(get_jwt_secret().encode(), f"limits:{sender}".encode(), hashlib.sha256).hexdigest()[:32]


@contextmanager
def _counting_together() -> Iterator[_SharedStore]:
    global _shared_table_ready
    with connect() as conn:
        # Held until the end of the transaction, by one request of all the machines.
        conn.execute(f"SELECT pg_advisory_xact_lock({_LIMITS_LOCK_ID})")
        if not _shared_table_ready:
            # Unlogged: written without the journal of the database, and emptied if it crashes.
            conn.execute("CREATE UNLOGGED TABLE IF NOT EXISTS api_limits (kind TEXT, sender TEXT, at DOUBLE PRECISION)")
            conn.execute("CREATE INDEX IF NOT EXISTS api_limits_by_sender ON api_limits (kind, sender, at)")
            conn.execute("CREATE INDEX IF NOT EXISTS api_limits_by_time ON api_limits (kind, at)")
        yield _SharedStore(conn)
    _shared_table_ready = True


@contextmanager
def _counting() -> Iterator[Any]:
    """One request at a time, in all the processes: parallel attempts cannot slip through."""
    global _store
    if _shared():
        with _counting_together() as shared:
            yield shared
        return
    with _lock:
        if _store is None:
            _store = _open_store()
        _store.execute("BEGIN IMMEDIATE")
        try:
            yield _store
        except BaseException:
            _store.execute("ROLLBACK")
            raise
        _store.execute("COMMIT")


def _forget_before(store: Any, kind: str, at: float) -> None:
    store.execute("DELETE FROM hits WHERE kind = ? AND at <= ?", (kind, at))


def _count(store: Any, kind: str, sender: str) -> tuple[int, float]:
    """How many, and the time of the oldest."""
    number, oldest = store.execute(
        "SELECT COUNT(*), MIN(at) FROM hits WHERE kind = ? AND sender = ?", (kind, sender)
    ).fetchone()
    return int(number), float(oldest or 0.0)


def _add(store: Any, kind: str, sender: str, at: float) -> None:
    store.execute("INSERT INTO hits (kind, sender, at) VALUES (?, ?, ?)", (kind, sender, at))


def _too_many(oldest: float, now: float) -> HTTPException:
    wait = LOGIN_WINDOW_SECONDS - (now - oldest)
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=t("auth.login.too_many", minutes=max(1, math.ceil(wait / 60))),
    )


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
        email = email.strip().lower()
        account = f"{area}:{ip}:{email}"
        limits = {account: LOGIN_MAX_FAILURES_PER_ACCOUNT, ip: LOGIN_MAX_FAILURES_PER_IP}
        self._account, self._at = account, _now()
        with _counting() as store:
            _forget_before(store, _LOGIN, self._at - LOGIN_WINDOW_SECONDS)
            _forget_before(store, _KNOWN_PLACE, self._at - LOGIN_KNOWN_PLACE_SECONDS)
            # Guesses sent from many addresses. The owner, where they usually sign in, still can.
            if email and not _count(store, _KNOWN_PLACE, account)[0]:
                limits[f"{area}:*:{email}"] = LOGIN_MAX_FAILURES_EVERYWHERE
            self._others = [key for key in limits if key != account]
            for key, limit in limits.items():
                number, oldest = _count(store, _LOGIN, key)
                if number >= limit:
                    raise _too_many(oldest, self._at)
            for key in limits:
                _add(store, _LOGIN, key, self._at)

    def accepted(self) -> None:
        """Logged in: forget this account's failures and this attempt."""
        with _counting() as store:
            store.execute("DELETE FROM hits WHERE kind = ? AND sender = ?", (_LOGIN, self._account))
            for key in self._others:
                store.execute("DELETE FROM hits WHERE kind = ? AND sender = ? AND at = ?", (_LOGIN, key, self._at))
            store.execute("DELETE FROM hits WHERE kind = ? AND sender = ?", (_KNOWN_PLACE, self._account))
            _add(store, _KNOWN_PLACE, self._account, self._at)


def check_public_form_limit(request: Request) -> None:
    """Sign-up and password reset: each one creates an account or sends an e-mail."""
    _count_form(client_ip(request), PUBLIC_FORM_MAX_PER_IP)


def check_school_code_limit(user_id: int) -> None:
    """By account, not by address: a whole class may join from the same network."""
    _count_form(f"school-code:{user_id}", PUBLIC_FORM_MAX_PER_IP)


def check_failure_limit(user_id: int) -> None:
    """Pages that stopped in the browser of one account."""
    _count_form(f"failure:{user_id}", PUBLIC_FORM_MAX_PER_IP)


def check_report_limit(request: Request) -> None:
    _count_form(f"report:{client_ip(request)}", REPORT_MAX_PER_IP)


def check_public_search_limit(request: Request) -> None:
    """Search of offers without an account: enough for people, not to copy every offer."""
    _count_form(f"search:{client_ip(request)}", PUBLIC_SEARCH_MAX_PER_IP)


def check_software_limit(request: Request, company_id: int | None) -> None:
    """Calls of a recruitment software. Without a valid key: as few tries as for a sign-in."""
    if company_id is None:
        _count_form(f"key:{client_ip(request)}", LOGIN_MAX_FAILURES_PER_IP)
        return
    now = _now()
    with _counting() as store:
        _forget_before(store, _SOFTWARE, now - 60)
        if _count(store, _SOFTWARE, str(company_id))[0] >= SOFTWARE_MAX_PER_MINUTE:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=t("company.error.api_limit"))
        _add(store, _SOFTWARE, str(company_id), now)


def _count_form(visitor: str, limit: int) -> None:
    now = _now()
    with _counting() as store:
        _forget_before(store, _FORM, now - LOGIN_WINDOW_SECONDS)
        number, oldest = _count(store, _FORM, visitor)
        if number >= limit:
            raise _too_many(oldest, now)
        _add(store, _FORM, visitor, now)


def count_view(request: Request, kind: str, number: int, add: Callable[[int], None]) -> None:
    """Adds a view to an open offer or to a company page: not for robots, nor for a visitor who comes back soon.

    The address stays in memory for the window; the database only keeps a number.
    """
    if _ROBOT.search(request.headers.get("user-agent", "")):
        return
    visitor, now = f"{kind}:{int(number)}:{client_ip(request)}", _now()
    with _counting() as store:
        _forget_before(store, _VIEW, now - OFFER_VIEW_WINDOW_SECONDS)
        if _count(store, _VIEW, visitor)[0]:
            return
        _add(store, _VIEW, visitor, now)
    add(number)


def check_cv_reading_limit(user_id: int) -> None:
    """Refuse with 429 past the limit of this candidate, or of all candidates together."""
    now = _now()
    with _counting() as store:
        _forget_before(store, _CV_READING, now - CV_PREFILL_WINDOW_SECONDS)
        own = _count(store, _CV_READING, str(int(user_id)))[0]
        total = store.execute("SELECT COUNT(*) FROM hits WHERE kind = ?", (_CV_READING,)).fetchone()[0]
        if own >= CV_PREFILL_MAX_PER_USER or total >= CV_PREFILL_MAX_TOTAL:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=t("api.background.too_many_readings")
            )
        _add(store, _CV_READING, str(int(user_id)), now)


def check_practice_limit(user_id: int) -> None:
    """Interview simulations of one candidate in a day: each may ask the AI for the questions, then for the review."""
    _check_daily(_PRACTICE, user_id, MAX_PRACTICES_A_DAY, "practice.error.limit")


def check_agreement_limit(school_id: int) -> None:
    """Agreements put by one school in a day: the AI reads each of them."""
    _check_daily(_AGREEMENT, school_id, MAX_AGREEMENTS_A_DAY, "agreement.error.limit")


def check_parent_mail_limit(user_id: int) -> None:
    """E-mails asking a parent for their agreement, from one candidate in a day."""
    _check_daily(_PARENT, user_id, MAX_PARENT_MAILS_A_DAY, "minor.error.limit")


def _check_daily(kind: str, user_id: int, most: int, message: str) -> None:
    now = _now()
    with _counting() as store:
        _forget_before(store, kind, now - 86_400)
        if _count(store, kind, str(int(user_id)))[0] >= most:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=t(message, count=most))
        _add(store, kind, str(int(user_id)), now)


def reset_login_attempts() -> None:
    with _counting() as store:
        store.execute("DELETE FROM hits")
