"""Notifications on the phones and computers of the candidates (Web Push, RFC 8030, 8291 and 8292).

Each browser is one row: the candidate turns it on there and picks what it announces.
The service of the browser (Google, Apple, Mozilla, Microsoft) carries the text, encrypted
for that browser only. The key of the site comes from ``JWT_SECRET``: nothing else to set up.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any
from urllib.parse import urlsplit

import http_ece
import jwt
import requests
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from auth import get_user_by_id
from config import get_app_base_url, get_jwt_secret, jwt_secret_is_permanent
from database import adapt_sql, connect, database_backend, existing_columns
from i18n import t
from observability import get_logger

logger = get_logger(__name__)

CHOICES = ("messages", "interviews", "offers", "week")
MAX_DEVICES = 10
# The server calls the address the browser gives: only the services of the browsers are accepted.
_SERVICES = ("fcm.googleapis.com", "jmt17.google.com", "web.push.apple.com")
_SERVICE_DOMAINS = (".push.apple.com", ".push.services.mozilla.com", ".notify.windows.com")
_CURVE_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
_KEPT_SECONDS = 24 * 3600  # a phone switched off longer than that does not get the notification
_TIMEOUT_SECONDS = 10


def ensure_push_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS push_devices (
            endpoint TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            p256dh TEXT NOT NULL,
            auth TEXT NOT NULL,
            password_mark TEXT NOT NULL,
            messages INTEGER NOT NULL DEFAULT 1,
            interviews INTEGER NOT NULL DEFAULT 1,
            offers INTEGER NOT NULL DEFAULT 1,
            week INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )
        """
    )
    if "week" not in existing_columns(conn, "push_devices"):  # added later: nobody has asked for it yet
        guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
        conn.execute(f"ALTER TABLE push_devices ADD COLUMN {guard}week INTEGER NOT NULL DEFAULT 0")
    conn.execute("CREATE INDEX IF NOT EXISTS push_devices_user_idx ON push_devices (user_id)")


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    text = text.rstrip("=")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _site_key() -> ec.EllipticCurvePrivateKey:
    """Same key in the API and in the scheduler."""
    seed = hmac.new(get_jwt_secret().encode(), b"web-push", hashlib.sha512).digest()
    return ec.derive_private_key(int.from_bytes(seed, "big") % (_CURVE_ORDER - 1) + 1, ec.SECP256R1())


def _public_bytes(key: ec.EllipticCurvePrivateKey) -> bytes:
    return key.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


def public_key() -> str | None:
    """Given to the browsers. None: the site has no lasting key, so notifications cannot work."""
    return _b64(_public_bytes(_site_key())) if jwt_secret_is_permanent() else None


def valid_endpoint(endpoint: str) -> bool:
    try:
        address = urlsplit(endpoint)
        host = address.hostname or ""
        plain = address.scheme == "https" and address.port is None and address.username is None
    except ValueError:
        return False
    return plain and (host in _SERVICES or host.endswith(_SERVICE_DOMAINS))


def _choices(row: Any) -> dict[str, bool]:
    return {name: bool(row[name]) for name in CHOICES}


def save_device(user: dict[str, Any], endpoint: str, p256dh: str, auth: str, choices: dict[str, bool]) -> dict[str, bool]:
    """Turns this browser on, or changes what it announces."""
    from persistence import init_persistence_tables, utc_now_iso

    init_persistence_tables()
    user_id = int(user["id"])
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                INSERT INTO push_devices
                    (endpoint, user_id, p256dh, auth, password_mark, messages, interviews, offers, week, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (endpoint) DO UPDATE SET
                    user_id = EXCLUDED.user_id, p256dh = EXCLUDED.p256dh, auth = EXCLUDED.auth,
                    password_mark = EXCLUDED.password_mark, messages = EXCLUDED.messages,
                    interviews = EXCLUDED.interviews, offers = EXCLUDED.offers, week = EXCLUDED.week
                """
            ),
            (
                endpoint, user_id, p256dh, auth, user["password_mark"],
                *(int(choices[name]) for name in CHOICES), utc_now_iso(),
            ),
        )
        devices = conn.execute(
            adapt_sql("SELECT endpoint FROM push_devices WHERE user_id = ? ORDER BY created_at DESC, endpoint"),
            (user_id,),
        ).fetchall()
        others = [row["endpoint"] for row in devices if row["endpoint"] != endpoint]
        for old in others[MAX_DEVICES - 1 :]:
            conn.execute(adapt_sql("DELETE FROM push_devices WHERE endpoint = ?"), (old,))
    return {name: bool(choices[name]) for name in CHOICES}


def check_device(user: dict[str, Any], endpoint: str) -> dict[str, bool] | None:
    """What this browser announces to the person who has just signed in, or None.

    A browser turned on by someone else is forgotten: the next person must not read their notifications.
    """
    from persistence import init_persistence_tables

    init_persistence_tables()
    with connect() as conn:
        row = conn.execute(adapt_sql("SELECT * FROM push_devices WHERE endpoint = ?"), (endpoint,)).fetchone()
        if not row:
            return None
        if int(row["user_id"]) != int(user["id"]):
            conn.execute(adapt_sql("DELETE FROM push_devices WHERE endpoint = ?"), (endpoint,))
            return None
        # Signed in again after a new password: this browser is trusted again.
        conn.execute(
            adapt_sql("UPDATE push_devices SET password_mark = ? WHERE endpoint = ?"), (user["password_mark"], endpoint)
        )
    return _choices(row)


def remove_device(user_id: int, endpoint: str) -> None:
    with connect() as conn:
        conn.execute(
            adapt_sql("DELETE FROM push_devices WHERE endpoint = ? AND user_id = ?"), (endpoint, int(user_id))
        )


def devices_of(user_id: int) -> list[dict[str, Any]]:
    """For the export of personal data."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT * FROM push_devices WHERE user_id = ? ORDER BY created_at"), (int(user_id),)
        ).fetchall()
    return [
        {"service": urlsplit(row["endpoint"]).hostname, "since": row["created_at"], **_choices(row)} for row in rows
    ]


@lru_cache(maxsize=64)
def _authorization(origin: str, hour: int, secret: str) -> str:
    """Signed once an hour for each service, as Apple asks. ``secret`` only renews the cached value."""
    key = _site_key()
    base = get_app_base_url()
    # An address is required, and Apple refuses the ones that are not public.
    claims = {"aud": origin, "exp": (hour + 12) * 3600, "sub": base if base.startswith("https://") else "https://localhost"}
    return f"vapid t={jwt.encode(claims, key, algorithm='ES256')}, k={_b64(_public_bytes(key))}"


def _post(row: Any, payload: bytes) -> bool:
    """False when the service no longer knows this browser: it is forgotten."""
    endpoint = row["endpoint"]
    address = urlsplit(endpoint)
    try:
        body = http_ece.encrypt(
            payload,
            salt=os.urandom(16),
            private_key=ec.generate_private_key(ec.SECP256R1()),
            dh=_unb64(row["p256dh"]),
            auth_secret=_unb64(row["auth"]),
            version="aes128gcm",
        )
    except (ValueError, http_ece.ECEException):
        gone, status = True, "bad key"
    else:
        response = requests.post(
            endpoint,
            data=body,
            headers={
                "Authorization": _authorization(
                    f"{address.scheme}://{address.netloc}", int(time.time() // 3600), get_jwt_secret()
                ),
                "Content-Encoding": "aes128gcm",
                "Content-Type": "application/octet-stream",
                "TTL": str(_KEPT_SECONDS),
                "Urgency": "high",
            },
            timeout=_TIMEOUT_SECONDS,
            allow_redirects=False,
        )
        if response.ok:
            return True
        status = str(response.status_code)
        # 403: turned on with a former key of the site.
        gone = response.status_code in (403, 404, 410)
    logger.warning("Notification refused by %s: %s", address.hostname, status)
    if gone:
        remove_device(int(row["user_id"]), endpoint)
    return False


def send(user_id: int, choice: str, title: str, text: str, path: str, *, endpoint: str = "") -> bool:
    """To every browser where this person asked for ``choice``; never to a blocked account.

    ``endpoint``: this browser only, whatever it announces. True when one service took it. Never raises.
    """
    if choice not in CHOICES:
        raise ValueError(choice)
    try:
        user = get_user_by_id(int(user_id))
        if not user or user["blocked_at"] or not jwt_secret_is_permanent():
            return False
        with connect() as conn:
            rows = conn.execute(
                adapt_sql("SELECT * FROM push_devices WHERE user_id = ? AND password_mark = ?"),
                (int(user_id), user["password_mark"]),
            ).fetchall()
    except Exception:  # noqa: BLE001
        logger.exception("Notification to user %s failed", user_id)
        return False
    # The services accept 4 KB, and phones show much less.
    payload = json.dumps({"title": title[:120], "body": text[:400], "path": path}, ensure_ascii=False).encode()
    sent = False
    for row in rows:
        if row["endpoint"] != endpoint if endpoint else not row[choice]:
            continue
        try:
            sent = _post(row, payload) or sent
        except Exception as exc:  # noqa: BLE001
            logger.warning("Notification to user %s not sent: %s", user_id, type(exc).__name__)
    return sent


def send_test(user: dict[str, Any], endpoint: str) -> bool:
    locale = str(user.get("preferred_language") or "fr")
    return send(
        int(user["id"]), "messages", t("push.test_title", locale=locale), t("push.test_text", locale=locale),
        "/alertes", endpoint=endpoint,
    )


def tell_offers(user: dict[str, Any], subject: str, offers: list[tuple[str, str]], path: str) -> bool:
    """``subject``: the one of the e-mail. ``offers``: (title, company)."""
    names = " · ".join(" – ".join(filter(None, offer)) for offer in offers[:3])
    return send(int(user["id"]), "offers", subject.removeprefix("[DowsonBost] "), names, path)


def tell_support_reply(user_id: int, message: str) -> None:
    """By e-mail with the whole ``message``, and on the phone without it. Once a day at most while nothing is read:
    not one for each line of a conversation. Never raises: run in background."""
    from services.companies import send_mail

    try:
        user = get_user_by_id(int(user_id))
        since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        with connect() as conn:
            unread = conn.execute(
                adapt_sql(
                    "SELECT COUNT(*) AS n FROM support_messages"
                    " WHERE user_id = ? AND sender_role = 'admin' AND read_at IS NULL AND created_at >= ?"
                ),
                (int(user_id), since),
            ).fetchone()["n"]
        if not user or user["blocked_at"] or unread != 1:
            return
    except Exception:  # noqa: BLE001
        logger.exception("Support answer to user %s not announced", user_id)
        return
    locale = str(user.get("preferred_language") or "fr")
    values = {"sender": "Support"}
    # Without a name: the message has its own greeting.
    send_mail(
        str(user["email"]), None, locale, "support_reply", "/support", {"message": message}
    )
    send(
        int(user_id), "messages", t("company.mail.message_subject", locale=locale, **values),
        t("company.mail.message_text", locale=locale, **values), "/support",
    )
