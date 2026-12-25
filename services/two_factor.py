"""Two-factor authentication: 6-digit codes from a phone app (TOTP, RFC 6238) and recovery codes.

Shared by the companies and the administrators, who are not all in ``users``: a row
is found by its ``account`` key (``user:12`` or ``admin:boss@example.com``).

The key given to the phone is computed from ``JWT_SECRET`` and a random value: only
the random value is stored, so a stolen database is not enough to make codes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import re
import secrets
import time
from typing import Any
from urllib.parse import quote, urlencode

import segno

from config import get_jwt_secret, jwt_secret_is_permanent
from constants import (
    PASSWORD_RESET_CODE_ALPHABET,
    TWO_FACTOR_MAX_TRIES,
    TWO_FACTOR_RECOVERY_CODES,
    TWO_FACTOR_TRIES_WINDOW_SECONDS,
)
from database import adapt_sql, connect
from i18n import t

ISSUER = "DowsonBost"
STEP_SECONDS = 30
_RECOVERY_LENGTH = 12


class TwoFactorError(ValueError):
    """Refused; the message is already in the user's language.

    428 means that the password is right and that a code must now be given.
    """

    def __init__(self, key: str, *, status: int = 400, **values: Any) -> None:
        super().__init__(t(key, **values))
        self.status = status


def user_account(user_id: int) -> str:
    return f"user:{int(user_id)}"


def admin_account(email: str) -> str:
    return f"admin:{email.strip().lower()}"


def ensure_two_factor_table(conn: Any) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS two_factor (
            account TEXT PRIMARY KEY,
            user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
            salt TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 0,
            last_step INTEGER NOT NULL DEFAULT 0,
            recovery_json TEXT NOT NULL DEFAULT '[]',
            tries INTEGER NOT NULL DEFAULT 0,
            tries_since INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS two_factor_user_idx ON two_factor (user_id)")


def totp(key: bytes, step: int) -> str:
    digest = hmac.new(key, step.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 15
    number = int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF
    return f"{number % 1_000_000:06d}"


def _key(account: str, salt: str) -> bytes:
    return hmac.new(get_jwt_secret().encode(), f"totp:{account}:{salt}".encode(), hashlib.sha256).digest()[:20]


def _hash_recovery(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def _row(conn: Any, account: str) -> Any:
    return conn.execute(adapt_sql("SELECT * FROM two_factor WHERE account = ?"), (account,)).fetchone()


def status(account: str) -> dict[str, Any]:
    with connect() as conn:
        row = _row(conn, account)
    enabled = bool(row and row["enabled"])
    return {"enabled": enabled, "recovery_left": len(json.loads(row["recovery_json"])) if enabled else 0}


def is_enabled(account: str) -> bool:
    return bool(status(account)["enabled"])


def begin(account: str, label: str, user_id: int | None = None) -> dict[str, str]:
    """New key to scan. Nothing is asked at login until ``enable`` has checked a first code."""
    if not jwt_secret_is_permanent():
        # A key drawn at each start would lock the account after a restart.
        raise TwoFactorError("two_factor.server_secret", status=503)
    salt = secrets.token_hex(16)
    with connect() as conn:
        conn.execute(adapt_sql("DELETE FROM two_factor WHERE account = ? AND enabled = 0"), (account,))
        added = conn.execute(
            adapt_sql("INSERT INTO two_factor (account, user_id, salt) VALUES (?, ?, ?) ON CONFLICT DO NOTHING"),
            (account, user_id, salt),
        ).rowcount
    if not added:
        raise TwoFactorError("two_factor.already_on", status=409)
    secret = base64.b32encode(_key(account, salt)).decode()
    query = urlencode({"secret": secret, "issuer": ISSUER})
    uri = f"otpauth://totp/{quote(f'{ISSUER}:{label}')}?{query}"
    return {"secret": secret, "uri": uri, "qr": segno.make(uri, error="m").svg_data_uri(scale=5, border=4, light="#fff")}


def enable(account: str, code: str) -> list[str]:
    """Turn it on with a first right code. Returns the recovery codes, shown once."""
    if is_enabled(account):
        raise TwoFactorError("two_factor.already_on", status=409)
    check_code(account, code)
    codes = [
        "".join(secrets.choice(PASSWORD_RESET_CODE_ALPHABET) for _ in range(_RECOVERY_LENGTH))
        for _ in range(TWO_FACTOR_RECOVERY_CODES)
    ]
    with connect() as conn:
        conn.execute(
            adapt_sql("UPDATE two_factor SET enabled = 1, recovery_json = ? WHERE account = ?"),
            (json.dumps([_hash_recovery(item) for item in codes]), account),
        )
    return ["-".join(item[i : i + 4] for i in range(0, _RECOVERY_LENGTH, 4)) for item in codes]


def disable(account: str) -> bool:
    with connect() as conn:
        return conn.execute(adapt_sql("DELETE FROM two_factor WHERE account = ?"), (account,)).rowcount > 0


def check_code(account: str, code: str) -> None:
    """Raise unless ``code`` comes from the phone, or is an unused recovery code."""
    with connect() as conn:
        problem = _check(conn, account, code)
    # Raised once the count of wrong codes is saved: an exception would undo it.
    if problem:
        raise problem


def _check(conn: Any, account: str, code: str) -> TwoFactorError | None:
    now = int(time.time())
    conn.execute(
        adapt_sql("UPDATE two_factor SET tries = 0, tries_since = ? WHERE account = ? AND tries_since <= ?"),
        (now, account, now - TWO_FACTOR_TRIES_WINDOW_SECONDS),
    )
    # Counted before looking at the code, so parallel guesses cannot slip through.
    counted = conn.execute(
        adapt_sql("UPDATE two_factor SET tries = tries + 1 WHERE account = ? AND tries < ?"),
        (account, TWO_FACTOR_MAX_TRIES),
    ).rowcount
    row = _row(conn, account)
    if not row:
        return TwoFactorError("two_factor.not_started", status=409)
    if not counted:
        wait = int(row["tries_since"]) + TWO_FACTOR_TRIES_WINDOW_SECONDS - now
        return TwoFactorError("auth.login.too_many", status=429, minutes=max(1, math.ceil(wait / 60)))
    if not _accept(conn, row, re.sub(r"[\s-]", "", code).upper(), now):
        return TwoFactorError("two_factor.wrong_code", status=401)
    conn.execute(adapt_sql("UPDATE two_factor SET tries = 0 WHERE account = ?"), (account,))
    return None


def _accept(conn: Any, row: Any, code: str, now: int) -> bool:
    account = row["account"]
    if re.fullmatch(r"[0-9]{6}", code):
        key, current = _key(account, row["salt"]), now // STEP_SECONDS
        # One step of tolerance for a phone whose clock is a little off.
        for step in (current - 1, current, current + 1):
            if hmac.compare_digest(totp(key, step), code):
                # A code works once, even when somebody saw it being typed.
                return conn.execute(
                    adapt_sql("UPDATE two_factor SET last_step = ? WHERE account = ? AND last_step < ?"),
                    (step, account, step),
                ).rowcount == 1
        return False
    unused = json.loads(row["recovery_json"])
    left = [item for item in unused if item != _hash_recovery(code)]
    if len(left) == len(unused):
        return False
    return conn.execute(
        adapt_sql("UPDATE two_factor SET recovery_json = ? WHERE account = ? AND recovery_json = ?"),
        (json.dumps(left), account, row["recovery_json"]),
    ).rowcount == 1
