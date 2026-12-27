"""JWT helpers for the REST API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from auth import admin_password_mark
from config import get_jwt_secret

JWT_ALGORITHM = "HS256"
JWT_TTL_HOURS = 12


def _create_token(user_id: int, email: str, *, two_factor: bool, **claims: Any) -> str:
    """``two_factor``: a code was given. Without it, a protected account refuses the token."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "iat": now,
        "exp": now + timedelta(hours=JWT_TTL_HOURS),
        **claims,
    }
    if two_factor:
        payload["mfa"] = True
    return jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)


def create_access_token(user: dict[str, Any], *, two_factor: bool = False) -> str:
    """``user``: from ``auth.get_user_by_id``. The session ends when the password changes."""
    return _create_token(int(user["id"]), user["email"], two_factor=two_factor, pwd=user["password_mark"])


def create_admin_token(email: str, user_id: int = 0, *, two_factor: bool = False) -> str:
    """The session ends when the password changes or when the address is no longer an administrator."""
    return _create_token(int(user_id or 0), email, two_factor=two_factor, adm=True, pwd=admin_password_mark(email))


def decode_access_token(token: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(token, get_jwt_secret(), algorithms=[JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None


def sign_ticket(kind: str, data: dict[str, Any], *, minutes: int) -> str:
    """Data given to the browser between two steps. The ``aud`` claim makes it useless as an access token."""
    expires = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    return jwt.encode({**data, "aud": kind, "exp": expires}, get_jwt_secret(), algorithm=JWT_ALGORITHM)


def read_ticket(kind: str, ticket: str) -> dict[str, Any] | None:
    try:
        return jwt.decode(
            ticket, get_jwt_secret(), algorithms=[JWT_ALGORITHM], audience=kind, options={"require": ["aud", "exp"]}
        )
    except jwt.PyJWTError:
        return None
