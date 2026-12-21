"""Application configuration — env first, Streamlit secrets as fallback."""

from __future__ import annotations

import json
import os
from typing import Any


def normalize_secret(value: Any) -> str:
    """Strip whitespace and surrounding quotes from secret values."""
    if value is None:
        return ""
    return str(value).strip().strip('"').strip("'").strip()


def get_secret_raw(key: str, default: Any = "") -> Any:
    """Read a secret without forcing to a single string (supports TOML arrays)."""
    env_value = os.getenv(key)
    if env_value is not None and str(env_value).strip():
        return env_value
    try:
        import streamlit as st

        return st.secrets[key]
    except (KeyError, FileNotFoundError, AttributeError, ImportError, RuntimeError):
        return default


_secrets_exported = False


def export_streamlit_secrets_to_environ() -> int:
    """Copy Streamlit secrets into os.environ for background worker threads.

    ``st.secrets`` is unreliable from a daemon thread (no ScriptRunContext).
    Call this on the Streamlit request thread before starting the analysis worker.
    """
    global _secrets_exported
    if _secrets_exported:
        return 0
    copied = 0
    secrets: Any = None
    try:
        import streamlit as st

        secrets = st.secrets
    except Exception:  # noqa: BLE001 — secrets are optional in local/CLI workers
        secrets = None
    if secrets is None:
        return 0

    keys: list[str] = []
    try:
        keys.extend(str(key) for key in secrets.keys())
    except Exception:  # noqa: BLE001
        keys = []
    for fallback in (
        "DATABASE_URL",
        "DATABASE_PASSWORD",
        "OPENAI_API_KEY",
        "GROQ_API_KEY",
        "GROQ_API_KEYS",
        "GEMINI_API_KEY",
        "GEMINI_API_KEYS",
        "OPENAI_API_KEYS",
        "AI_PROVIDER",
        "ADZUNA_APP_ID",
        "ADZUNA_APP_KEY",
        "SERPAPI_API_KEY",
        "HUNTER_API_KEY",
        "API_BASE_URL",
        "JWT_SECRET",
        "JOOBLE_API_KEY",
        "CAREERJET_API_KEY",
        "APIFY_API_TOKEN",
        "RESEND_API_KEY",
        "BREVO_API_KEY",
        "EMAIL_FROM",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USER",
        "SMTP_PASSWORD",
        "SMTP_FROM",
        *(
            f"{prefix}_{index}"
            for prefix in ("GROQ_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY")
            for index in range(2, 9)
        ),
    ):
        if fallback not in keys:
            keys.append(fallback)

    for key in keys:
        if str(os.environ.get(key) or "").strip():
            continue
        try:
            raw = secrets[key]
        except Exception:  # noqa: BLE001
            continue
        if isinstance(raw, dict):
            continue
        if isinstance(raw, list):
            items = [normalize_secret(item) for item in raw if normalize_secret(item)]
            text = json.dumps(items, ensure_ascii=False) if items else ""
        else:
            text = normalize_secret(raw)
        if not text:
            continue
        os.environ[key] = text
        copied += 1
    _secrets_exported = True
    return copied


def get_secret(key: str, default: str = "") -> str:
    """Read from environment first, then Streamlit secrets."""
    raw = get_secret_raw(key, default)
    if isinstance(raw, list):
        return normalize_secret(str(raw[0])) if raw else default
    return normalize_secret(raw)


def get_database_url() -> str:
    return get_secret("DATABASE_URL", "")


def get_database_password() -> str:
    return get_secret("DATABASE_PASSWORD", "")


JWT_SECRET_MIN_LENGTH = 32
_WEAK_JWT_SECRETS = frozenset(
    {
        "change-me-in-production",
        "changez-moi-en-production",
        "secret",
        "changeme",
        "change-me",
    }
)
_ephemeral_jwt_secret = ""


class InsecureJwtSecretError(RuntimeError):
    """JWT_SECRET is set to a known default or is too short to be safe."""


def get_jwt_secret() -> str:
    """Return the HMAC key used to sign API tokens.

    - ``JWT_SECRET`` (or ``SECRET_KEY``) must be at least 32 characters and not a
      known placeholder, otherwise the API refuses to sign or verify tokens.
    - When neither is set, a random key is generated for this process. Tokens then
      stop working after a restart and are not shared between machines, but nobody
      can forge them. Set ``JWT_SECRET`` in production.
    """
    global _ephemeral_jwt_secret
    configured = get_secret("JWT_SECRET", "") or get_secret("SECRET_KEY", "")
    if configured:
        if configured.lower() in _WEAK_JWT_SECRETS or len(configured) < JWT_SECRET_MIN_LENGTH:
            raise InsecureJwtSecretError(
                "JWT_SECRET est trop faible : utilisez au moins "
                f"{JWT_SECRET_MIN_LENGTH} caractères aléatoires "
                '(python -c "import secrets; print(secrets.token_urlsafe(48))").'
            )
        return configured
    if not _ephemeral_jwt_secret:
        import logging
        import secrets as _secrets

        _ephemeral_jwt_secret = _secrets.token_urlsafe(48)
        logging.getLogger(__name__).warning(
            "JWT_SECRET absent : clé aléatoire générée pour ce processus. "
            "Les jetons API seront invalidés au redémarrage. Définissez JWT_SECRET en production."
        )
    return _ephemeral_jwt_secret


def get_app_base_url() -> str:
    return get_secret("APP_BASE_URL", "http://localhost:8501").rstrip("/")


def get_api_base_url() -> str:
    """Remote FastAPI URL. Empty means Streamlit starts an embedded API."""
    return get_secret("API_BASE_URL", get_secret("DOWSONBOST_API_URL", "")).rstrip("/")


def get_embedded_api_port() -> int:
    raw = get_secret("API_EMBEDDED_PORT", "8765")
    try:
        return max(1024, min(int(raw), 65535))
    except (TypeError, ValueError):
        return 8765


def _as_secret_list(raw: Any) -> list[str]:
    if raw is None or raw == "":
        return []
    if isinstance(raw, list):
        return [str(item) for item in raw]
    text = str(raw).strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, list):
            return [str(item) for item in parsed]
    return [part.strip() for part in text.replace(";", ",").split(",") if part.strip()]


_PROVIDER_SECRET_NAMES = {
    "groq": ("GROQ_API_KEY", "GROQ_API_KEYS"),
    "gemini": ("GEMINI_API_KEY", "GEMINI_API_KEYS"),
    "openai": ("OPENAI_API_KEY", "OPENAI_API_KEYS"),
}


def collect_raw_provider_api_keys(provider: str, *, numbered_max: int = 8) -> list[str]:
    """All configured keys for a provider: primary, list, and KEY_2…KEY_N."""
    names = _PROVIDER_SECRET_NAMES.get(provider)
    if not names:
        return []
    singular, plural = names
    collected: list[str] = []
    seen: set[str] = set()

    def _extend(raw: Any) -> None:
        for item in _as_secret_list(raw):
            key = normalize_secret(item)
            if not key or key in seen:
                continue
            seen.add(key)
            collected.append(key)

    _extend(get_secret_raw(plural, ""))
    primary = normalize_secret(get_secret(singular))
    if primary:
        if primary in seen:
            collected.remove(primary)
        collected.insert(0, primary)
        seen.add(primary)
    for index in range(2, max(2, int(numbered_max)) + 1):
        _extend(get_secret_raw(f"{singular}_{index}", ""))
    return collected


def get_admin_emails() -> frozenset[str]:
    """Admin e-mails configured in secrets (passwords are required separately)."""
    return frozenset(email for email, _password in get_admin_accounts())


def get_admin_accounts() -> list[tuple[str, str]]:
    """Admin login pairs from Streamlit secrets / env: e-mail + password.

    Supported formats:
    - ADMIN_EMAIL + ADMIN_PASSWORD
    - ADMIN_EMAILS = ["a@x.com"] and ADMIN_PASSWORDS = ["secret"] (same order)
    - ADMIN_ACCOUNTS = [{email = "...", password = "..."}]
    """
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()

    def _add(email: str, password: str) -> None:
        cleaned_email = normalize_secret(email).lower()
        cleaned_password = str(password or "").strip()
        if not cleaned_email or "@" not in cleaned_email or not cleaned_password:
            return
        if cleaned_email in seen:
            pairs[:] = [(e, p) for e, p in pairs if e != cleaned_email]
        seen.add(cleaned_email)
        pairs.append((cleaned_email, cleaned_password))

    raw_accounts = get_secret_raw("ADMIN_ACCOUNTS", "")
    if isinstance(raw_accounts, str) and raw_accounts.strip().startswith("["):
        try:
            raw_accounts = json.loads(raw_accounts)
        except json.JSONDecodeError:
            raw_accounts = []
    if isinstance(raw_accounts, list):
        for item in raw_accounts:
            if isinstance(item, dict):
                _add(
                    str(item.get("email") or item.get("EMAIL") or ""),
                    str(item.get("password") or item.get("PASSWORD") or ""),
                )

    emails = [normalize_secret(item).lower() for item in _as_secret_list(get_secret_raw("ADMIN_EMAILS", ""))]
    emails = [email for email in emails if email and "@" in email]
    passwords = [str(item).strip() for item in _as_secret_list(get_secret_raw("ADMIN_PASSWORDS", ""))]
    for email, password in zip(emails, passwords):
        _add(email, password)

    _add(get_secret("ADMIN_EMAIL", ""), get_secret("ADMIN_PASSWORD", ""))
    return pairs
