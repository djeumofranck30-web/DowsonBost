"""JWT helpers for the REST API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt

from config import get_jwt_secret

JWT_ALGORITHM = "HS256"
JWT_TTL_HOURS = 12


def create_access_token(user_id: int, email: str, *, admin: bool = False, two_factor: bool = False) -> str:
    """``two_factor``: a code was given. Without it, a protected account refuses the token."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "iat": now,
        "exp": now + timedelta(hours=JWT_TTL_HOURS),
    }
    if admin:
        payload["adm"] = True
    if two_factor:
        payload["mfa"] = True
    return jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)


def create_admin_token(email: str, user_id: int = 0, *, two_factor: bool = False) -> str:
    return create_access_token(int(user_id or 0), email, admin=True, two_factor=two_factor)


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
