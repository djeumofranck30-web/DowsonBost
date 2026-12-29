"""Keys saved from the administration space: one row of ``admin_settings``, each key encrypted.

The encryption key is drawn from ``JWT_SECRET``: a stolen database or backup is not enough to read them.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import json
import secrets
import threading
import time
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from config import get_jwt_secret
from database import adapt_sql, connect
from observability import get_logger
from persistence import init_persistence_tables

logger = get_logger(__name__)
CACHE_SEC = 5.0


class KeyChangeError(ValueError):
    """Refused change; the message is for the administrator."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class SavedRow:
    """One row, read again every ``CACHE_SEC`` by each process."""

    def __init__(self, name: str, empty: dict[str, Any]) -> None:
        self._name, self._empty = name, empty
        self._cache: tuple[float, dict[str, Any]] | None = None
        self._lock = threading.Lock()

    def forget(self) -> None:
        self._cache = None

    def _read(self, conn: Any) -> dict[str, Any]:
        row = conn.execute(adapt_sql("SELECT value FROM admin_settings WHERE name = ?"), (self._name,)).fetchone()
        return copy.deepcopy(self._empty) | (json.loads(row["value"]) if row else {})

    def read(self) -> dict[str, Any]:
        known = self._cache
        if known and time.monotonic() - known[0] < CACHE_SEC:
            return known[1]
        try:
            init_persistence_tables()
            with connect() as conn:
                found = self._read(conn)
        except Exception:
            if not known:
                raise
            # The database is away for a moment: the choice stays, it never falls back to another service.
            found = known[1]
        self._cache = (time.monotonic(), found)
        return found

    def change(self, edit: Callable[[dict[str, Any]], Any]) -> None:
        init_persistence_tables()
        # One change at a time: everything lives in the same row.
        with self._lock, connect() as conn:
            known = self._read(conn)
            edit(known)
            conn.execute(
                adapt_sql(
                    "INSERT INTO admin_settings (name, value) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value"
                ),
                (self._name, json.dumps(known)),
            )
        self.forget()


def _cipher() -> AESGCM:
    return AESGCM(hmac.new(get_jwt_secret().encode(), b"ai-service-keys", hashlib.sha256).digest())


def lock_up(service: str, key: str) -> str:
    nonce = secrets.token_bytes(12)
    return base64.b64encode(nonce + _cipher().encrypt(nonce, key.encode(), service.encode())).decode()


def open_up(service: str, locked: str) -> str:
    """Empty when ``JWT_SECRET`` has changed since: the key must be given again."""
    try:
        raw = base64.b64decode(locked)
        return _cipher().decrypt(raw[:12], raw[12:], service.encode()).decode()
    except (InvalidTag, ValueError):
        logger.error("The saved key of %s cannot be read: JWT_SECRET has changed", service)
        return ""


def stamp(by: str) -> dict[str, str]:
    """When a change was made, and by whom."""
    return {"since": datetime.now(timezone.utc).replace(microsecond=0).isoformat(), "by": by}
