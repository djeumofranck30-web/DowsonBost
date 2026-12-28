"""Link with the recruitment software of a company: a key to read and write, and a call at each event.

The key is shown once and only its fingerprint is kept. The calls (« webhooks ») carry numbers, never a CV nor a name:
the software comes back with its key to read the file. They are signed, and never go to a private network.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlsplit

import requests

from database import adapt_sql, connect, database_backend
from observability import get_logger
from services.companies import CompanyError, now_iso
from services.safe_fetch import post_json

logger = get_logger(__name__)

PREFIX = "dbk_"
MAX_KEYS = 5
EVENTS = ("application.created", "application.updated", "application.withdrawn", "ping")
# Tried again by the scheduler, then given up.
_WAITS = (timedelta(minutes=5), timedelta(hours=1), timedelta(hours=12))
_TIMEOUT = 8


def ensure_api_tables(conn: Any) -> None:
    pk = "SERIAL PRIMARY KEY" if database_backend() == "postgres" else "INTEGER PRIMARY KEY AUTOINCREMENT"
    for sql in (
        f"""
        CREATE TABLE IF NOT EXISTS company_api_keys (
            id {pk},
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            hint TEXT NOT NULL,
            key_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            last_used_at TEXT NOT NULL DEFAULT ''
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS company_webhooks (
            company_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            url TEXT NOT NULL,
            secret TEXT NOT NULL,
            last_status TEXT NOT NULL DEFAULT '',
            last_at TEXT NOT NULL DEFAULT ''
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS company_webhook_calls (
            id {pk},
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            body TEXT NOT NULL,
            tries INTEGER NOT NULL DEFAULT 0,
            next_at TEXT NOT NULL
        )
        """,
        # Number of the offer in the software of the company: sending it again changes the offer, not a second one.
        """
        CREATE TABLE IF NOT EXISTS company_offer_refs (
            company_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            external_id TEXT NOT NULL,
            offer_id INTEGER NOT NULL REFERENCES company_offers(id) ON DELETE CASCADE,
            PRIMARY KEY (company_id, external_id)
        )
        """,
        "CREATE INDEX IF NOT EXISTS company_offer_refs_offer_idx ON company_offer_refs (offer_id)",
    ):
        conn.execute(sql)


# --- Keys -----------------------------------------------------------------


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def read_link(company_id: int) -> dict[str, Any]:
    """What the page of the company shows: neither the keys nor their fingerprints."""
    with connect() as conn:
        keys = conn.execute(
            adapt_sql(
                "SELECT id, name, hint, created_at, last_used_at FROM company_api_keys WHERE company_id = ? ORDER BY id"
            ),
            (int(company_id),),
        ).fetchall()
        hook = conn.execute(
            adapt_sql("SELECT url, secret, last_status, last_at FROM company_webhooks WHERE company_id = ?"),
            (int(company_id),),
        ).fetchone()
    return {"keys": [dict(row) for row in keys], "webhook": dict(hook) if hook else None}


def create_key(company_id: int, name: str) -> str:
    name = " ".join(name.replace("\x00", "").split())[:60]
    if not name:
        raise CompanyError("company.error.key_name")
    key = PREFIX + secrets.token_urlsafe(32)
    with connect() as conn:
        used = conn.execute(
            adapt_sql("SELECT COUNT(*) AS n FROM company_api_keys WHERE company_id = ?"), (int(company_id),)
        ).fetchone()
        if int(used["n"]) >= MAX_KEYS:
            raise CompanyError("company.error.too_many_keys", count=MAX_KEYS)
        conn.execute(
            adapt_sql(
                "INSERT INTO company_api_keys (company_id, name, hint, key_hash, created_at) VALUES (?, ?, ?, ?, ?)"
            ),
            (int(company_id), name, f"{key[:8]}…{key[-4:]}", _hash(key), now_iso()),
        )
    return key


def delete_key(company_id: int, key_id: int) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql("DELETE FROM company_api_keys WHERE id = ? AND company_id = ?"), (int(key_id), int(company_id))
        )


def company_of_key(key: str) -> int | None:
    if not key.startswith(PREFIX):
        return None
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT id, company_id, last_used_at FROM company_api_keys WHERE key_hash = ?"), (_hash(key),)
        ).fetchone()
        now = now_iso()
        if row and row["last_used_at"][:13] != now[:13]:  # once an hour is precise enough
            conn.execute(adapt_sql("UPDATE company_api_keys SET last_used_at = ? WHERE id = ?"), (now, row["id"]))
    return int(row["company_id"]) if row else None


# --- Offers by their number in the other software -------------------------


def offer_of_ref(company_id: int, external_id: str) -> int | None:
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT offer_id FROM company_offer_refs WHERE company_id = ? AND external_id = ?"),
            (int(company_id), external_id),
        ).fetchone()
    return int(row["offer_id"]) if row else None


def keep_ref(company_id: int, external_id: str, offer_id: int) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                INSERT INTO company_offer_refs (company_id, external_id, offer_id) VALUES (?, ?, ?)
                ON CONFLICT (company_id, external_id) DO UPDATE SET offer_id = EXCLUDED.offer_id
                """
            ),
            (int(company_id), external_id, int(offer_id)),
        )


def refs_of(company_id: int) -> dict[int, str]:
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT offer_id, external_id FROM company_offer_refs WHERE company_id = ?"), (int(company_id),)
        ).fetchall()
    return {int(row["offer_id"]): row["external_id"] for row in rows}


# --- Calls ----------------------------------------------------------------


def set_webhook(company_id: int, url: str) -> None:
    """A new address has a new secret. Empty: no calls any more."""
    url = url.strip()
    with connect() as conn:
        if not url:
            conn.execute(adapt_sql("DELETE FROM company_webhooks WHERE company_id = ?"), (int(company_id),))
            conn.execute(adapt_sql("DELETE FROM company_webhook_calls WHERE company_id = ?"), (int(company_id),))
            return
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or "." not in parts.hostname or parts.username or len(url) > 500:
            raise CompanyError("company.error.webhook_url")
        conn.execute(
            adapt_sql(
                """
                INSERT INTO company_webhooks (company_id, url, secret) VALUES (?, ?, ?)
                ON CONFLICT (company_id) DO UPDATE SET url = EXCLUDED.url, secret = EXCLUDED.secret,
                    last_status = '', last_at = ''
                """
            ),
            (int(company_id), url, "whsec_" + secrets.token_urlsafe(24)),
        )


def signature(secret: str, body: str) -> str:
    return "sha256=" + hmac.new(secret.encode(), body.encode(), hashlib.sha256).hexdigest()


def _send(company_id: int, body: str) -> bool | None:
    """None when the company has no address any more."""
    with connect() as conn:
        hook = conn.execute(
            adapt_sql("SELECT url, secret FROM company_webhooks WHERE company_id = ?"), (int(company_id),)
        ).fetchone()
    if not hook:
        return None
    try:
        code = post_json(
            hook["url"], body, {"X-DowsonBost-Signature": signature(hook["secret"], body)}, timeout=_TIMEOUT
        )
        done, status = 200 <= code < 300, str(code)
    except requests.RequestException as exc:
        logger.info("Webhook of company %s failed: %s", company_id, type(exc).__name__)
        done, status = False, "unreachable"
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE company_webhooks SET last_status = ?, last_at = ? WHERE company_id = ?"),
            ("ok" if done else status, now_iso(), int(company_id)),
        )
    return done


def call(company_id: int, event: str, **data: Any) -> bool:
    """Tells the software of the company, if it has one. Never raises: run in background."""
    try:
        body = json.dumps({"event": event, "at": now_iso(), **data})
        done = _send(company_id, body)
        if done is False and event != "ping":
            with connect() as conn:
                conn.execute(
                    adapt_sql("INSERT INTO company_webhook_calls (company_id, body, tries, next_at) VALUES (?, ?, 1, ?)"),
                    (int(company_id), body, (datetime.now(timezone.utc) + _WAITS[0]).replace(microsecond=0).isoformat()),
                )
        return bool(done)
    except Exception:  # noqa: BLE001
        logger.exception("Webhook %s of company %s", event, company_id)
        return False


def run_due_webhook_calls(now: datetime | None = None) -> dict[str, int]:
    now = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    counts = {"sent": 0, "again": 0, "dropped": 0}
    with connect() as conn:
        due = conn.execute(
            adapt_sql("SELECT * FROM company_webhook_calls WHERE next_at <= ? ORDER BY id LIMIT 200"), (now.isoformat(),)
        ).fetchall()
    for row in due:
        done, tries = _send(row["company_id"], row["body"]), int(row["tries"])
        with connect() as conn:
            if done is False and tries < len(_WAITS):
                conn.execute(
                    adapt_sql("UPDATE company_webhook_calls SET tries = ?, next_at = ? WHERE id = ?"),
                    (tries + 1, (now + _WAITS[tries]).isoformat(), row["id"]),
                )
                counts["again"] += 1
            else:
                conn.execute(adapt_sql("DELETE FROM company_webhook_calls WHERE id = ?"), (row["id"],))
                counts["sent" if done else "dropped"] += 1
    return counts
