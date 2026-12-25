"""« Continuer avec Google » for candidates (OpenID Connect, authorization code flow).

The browser goes to Google and comes back with a code, which this server exchanges
for the person's identity. No Google script runs on the site.
"""

from __future__ import annotations

import hmac
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import jwt
import requests

from config import get_app_base_url, get_secret
from observability import get_logger

logger = get_logger(__name__)

AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")
CALLBACK_PATH = "/connexion/google"


class GoogleSignInError(RuntimeError):
    """Google refused the code, could not be reached, or sent an identity we cannot trust."""


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    full_name: str
    # Google hosts this mailbox: its owner is whoever signs in with it today.
    owns_mailbox: bool


def _credentials() -> tuple[str, str]:
    return get_secret("GOOGLE_CLIENT_ID"), get_secret("GOOGLE_CLIENT_SECRET")


def google_configured() -> bool:
    return all(_credentials())


def _redirect_uri() -> str:
    return f"{get_app_base_url()}{CALLBACK_PATH}"


def authorize_url(state: str, nonce: str) -> str:
    return f"{AUTHORIZE_URL}?" + urlencode(
        {
            "client_id": _credentials()[0],
            "redirect_uri": _redirect_uri(),
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "prompt": "select_account",
        }
    )


def fetch_identity(code: str, nonce: str) -> GoogleIdentity:
    client_id, client_secret = _credentials()
    try:
        response = requests.post(
            TOKEN_URL,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": _redirect_uri(),
                "grant_type": "authorization_code",
            },
            timeout=10,
        )
        answer = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise GoogleSignInError("Google is unreachable") from exc
    if not response.ok or not isinstance(answer, dict) or not answer.get("id_token"):
        # ``error`` is a fixed word such as invalid_grant or redirect_uri_mismatch.
        reason = answer.get("error") if isinstance(answer, dict) else ""
        logger.warning("Google refused the sign-in: %s %s", response.status_code, reason)
        raise GoogleSignInError("Google refused the code")
    return _read_identity(str(answer["id_token"]), client_id, nonce)


def _read_identity(id_token: str, client_id: str, nonce: str) -> GoogleIdentity:
    # Received straight from Google over HTTPS: the signature adds nothing (OpenID Connect Core, 3.1.3.7).
    try:
        claims: dict[str, Any] = jwt.decode(id_token, options={"verify_signature": False})
    except jwt.PyJWTError as exc:
        raise GoogleSignInError("Unreadable identity") from exc
    email = str(claims.get("email") or "").strip().lower()
    trusted = (
        claims.get("iss") in ISSUERS
        and claims.get("aud") == client_id
        and float(claims.get("exp") or 0) > time.time()
        and hmac.compare_digest(str(claims.get("nonce") or "").encode(), nonce.encode())
        and claims.get("sub")
        and email
        and claims.get("email_verified") is True
    )
    if not trusted:
        raise GoogleSignInError("Identity refused")
    return GoogleIdentity(
        sub=str(claims["sub"]),
        email=email,
        full_name=str(claims.get("name") or ""),
        owns_mailbox=email.endswith("@gmail.com") or bool(claims.get("hd")),
    )
