"""A candidate changes the e-mail address of their account.

The address changes once a code sent to the new one is typed. An open session is not
enough: the password is asked first. Accounts opened with Google have none, so a second
code goes to the current address and both are needed. The link with Google stays: it
relies on the number of the Google account, not on the address.
"""

from __future__ import annotations

import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from auth import (
    _generate_reset_code,
    _hash_reset_token,
    _normalize_reset_code,
    _parse_iso_datetime,
    get_user_by_email,
    get_user_by_id,
    user_password_matches,
)
from constants import (
    EMAIL_CONFIRM_CODE_TTL_SECONDS,
    PASSWORD_RESET_CODE_MAX_ATTEMPTS,
    PASSWORD_RESET_CODE_RESEND_COOLDOWN_SECONDS,
)
from database import adapt_sql, connect, is_unique_violation
from i18n import t


def _digest(new_email: str, code: str, current_code: str) -> str:
    """One value for both codes and the address, so that none can be swapped."""
    parts = (new_email, _normalize_reset_code(code), _normalize_reset_code(current_code))
    return _hash_reset_token(":".join(parts))


def request_change(user: dict[str, Any], new_email: str, password: str) -> tuple[bool, str]:
    """Send the code(s). Nothing changes on the account until ``confirm_change``."""
    from email_service import email_configured, send_email_change_code
    from services.companies import send_mail

    user_id, new_email = int(user["id"]), new_email.strip().lower()
    if user["has_password"] and not user_password_matches(user_id, password):
        return False, t("auth.password.current_wrong")
    if new_email == str(user["email"]).lower():
        return False, t("auth.email_change.same")
    if not email_configured():
        return False, t("email.service_not_configured")
    taken = bool(get_user_by_email(new_email))
    now = datetime.now(timezone.utc)
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT new_email, confirm_code_hash, confirm_sent_at FROM users WHERE id = ?"), (user_id,)
        ).fetchone()
    if row["confirm_code_hash"] and row["new_email"] == new_email:
        waited = (now - _parse_iso_datetime(row["confirm_sent_at"])).total_seconds()
        if waited < PASSWORD_RESET_CODE_RESEND_COOLDOWN_SECONDS:
            return False, t(
                "auth.reset.code_wait", seconds=max(1, int(PASSWORD_RESET_CODE_RESEND_COOLDOWN_SECONDS - waited))
            )

    code, current_code = _generate_reset_code(), "" if user["has_password"] else _generate_reset_code()
    for address, value in ((new_email, code), (str(user["email"]), current_code)):
        if not value:
            continue
        if taken and address == new_email:
            # The same answer as for a free address: only the owner of the mailbox learns that it is taken.
            send_mail(address, "", user["preferred_language"], "account_exists", "/mot-de-passe-oublie", {})
            code = secrets.token_hex(16)  # nobody receives it, so no code will be right
            continue
        sent, detail = send_email_change_code(address, value, locale=user["preferred_language"])
        if not sent:
            return False, t("auth.confirm.send_failed", error=detail)
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                UPDATE users SET new_email = ?, confirm_code_hash = ?, confirm_expires_at = ?,
                    confirm_sent_at = ?, confirm_attempts = 0
                WHERE id = ?
                """
            ),
            (
                new_email,
                _digest(new_email, code, current_code),
                (now + timedelta(seconds=EMAIL_CONFIRM_CODE_TTL_SECONDS)).isoformat(),
                now.isoformat(),
                user_id,
            ),
        )
    if current_code:
        return True, t("auth.email_change.two_sent", new=new_email, current=user["email"])
    return True, t("auth.confirm.sent", email=new_email)


def confirm_change(user_id: int, code: str, current_code: str = "") -> tuple[bool, str]:
    with connect() as conn:
        # Counted before looking at the code, so parallel guesses cannot slip through.
        counted = conn.execute(
            adapt_sql(
                "UPDATE users SET confirm_attempts = confirm_attempts + 1 WHERE id = ? AND confirm_attempts < ?"
            ),
            (user_id, PASSWORD_RESET_CODE_MAX_ATTEMPTS),
        ).rowcount
        row = conn.execute(
            adapt_sql("SELECT new_email, confirm_code_hash, confirm_expires_at FROM users WHERE id = ?"), (user_id,)
        ).fetchone()
    now = datetime.now(timezone.utc)
    if not row["new_email"] or not row["confirm_code_hash"] or _parse_iso_datetime(row["confirm_expires_at"]) <= now:
        return False, t("auth.reset.code_expired")
    if not counted:
        return False, t("auth.reset.code_locked")
    new_email, expected = str(row["new_email"]), str(row["confirm_code_hash"])
    if not hmac.compare_digest(expected, _digest(new_email, code, current_code)):
        return False, t("auth.reset.code_invalid")
    try:
        with connect() as conn:
            changed = conn.execute(
                adapt_sql(
                    """
                    UPDATE users SET email = ?, new_email = '', confirm_code_hash = '', confirm_attempts = 0
                    WHERE id = ? AND confirm_code_hash = ?
                    """
                ),
                (new_email, user_id, expected),
            ).rowcount
            if not changed:  # used or replaced by a parallel request
                return False, t("auth.reset.code_expired")
            # The former mailbox must not open the account any more.
            for table in ("password_reset_tokens", "password_reset_codes"):
                conn.execute(
                    adapt_sql(f"UPDATE {table} SET used_at = ? WHERE user_id = ? AND used_at IS NULL"),
                    (now.isoformat(), user_id),
                )
    except Exception as exc:  # noqa: BLE001
        if is_unique_violation(exc):  # somebody signed up with it in the meantime
            return False, t("auth.register.email_exists")
        raise
    return True, t("auth.email_change.done", email=new_email)


def tell_former_address(user: dict[str, Any]) -> None:
    """``user``: as they were before the change. Never raises: run in background."""
    from services.admin_events import record_email_change
    from services.companies import send_mail

    after = get_user_by_id(int(user["id"]))
    if after:
        record_email_change(user_id=int(user["id"]), before=str(user["email"]), after=str(after["email"]))
    send_mail(
        str(user["email"]), str(user["full_name"]), str(user["preferred_language"]),
        "email_changed", "/mentions-legales", {},
    )
