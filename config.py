"""Application configuration, read from environment variables."""

from __future__ import annotations

import json
import os
import secrets
from typing import Any


def normalize_secret(value: Any) -> str:
    """Strip whitespace and surrounding quotes from secret values."""
    if value is None:
        return ""
    return str(value).strip().strip('"').strip("'").strip()


def get_secret_raw(key: str, default: Any = "") -> Any:
    """Read a secret from the environment (``.env`` is loaded by ``load_env_file``)."""
    env_value = os.getenv(key)
    if env_value is not None and str(env_value).strip():
        return env_value
    return default


def load_env_file(path: str | os.PathLike[str] | None = None) -> int:
    """Load ``KEY=value`` lines from a ``.env`` file into ``os.environ``.

    Variables already set in the environment win. Used by the CLI scripts so a
    developer can run them outside Docker Compose with the same ``.env``.
    """
    from pathlib import Path

    env_path = Path(path) if path else Path(__file__).resolve().parent / ".env"
    if not env_path.is_file():
        return 0
    loaded = 0
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :]
        key, _, value = line.partition("=")
        key = key.strip()
        value = normalize_secret(value)
        if not key or str(os.environ.get(key) or "").strip():
            continue
        os.environ[key] = value
        loaded += 1
    return loaded


# Keys of the outside services, which the owner can also save or pause in the administration space.
# Never the secrets of the server itself: database, JWT_SECRET, administrators.
OUTSIDE_SECRETS = frozenset(
    {
        "FRANCE_TRAVAIL_CLIENT_ID", "FRANCE_TRAVAIL_CLIENT_SECRET", "SERPAPI_API_KEY", "CAREERJET_API_KEY",
        "JOOBLE_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY", "ADZUNA_ENABLED", "APIFY_API_TOKEN", "HUNTER_API_KEY",
        "BREVO_API_KEY", "RESEND_API_KEY", "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD",
        "GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET",
    }
)


def get_secret(key: str, default: str = "") -> str:
    """Read a secret as a stripped string: from the administration space for ``OUTSIDE_SECRETS``, or the environment."""
    if key in OUTSIDE_SECRETS:
        from services.service_keys import saved_value

        saved = saved_value(key)
        if saved is not None:
            return saved or default
    return get_server_secret(key, default)


def get_server_secret(key: str, default: str = "") -> str:
    """Read a secret from the environment only."""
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
_SHARED_JWT_SECRET = "DOWSONBOST_TEMPORARY_JWT_SECRET"


class InsecureJwtSecretError(RuntimeError):
    """JWT_SECRET is set to a known default or is too short to be safe."""


def jwt_secret_is_permanent() -> bool:
    """False when the key is drawn again at each start (``JWT_SECRET`` missing)."""
    return bool(get_secret("JWT_SECRET", "") or get_secret("SECRET_KEY", ""))


def share_temporary_jwt_secret() -> None:
    """Without ``JWT_SECRET``: one key for all the processes of the API, which inherit the environment."""
    if not jwt_secret_is_permanent():
        os.environ[_SHARED_JWT_SECRET] = secrets.token_urlsafe(48)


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

        _ephemeral_jwt_secret = os.getenv(_SHARED_JWT_SECRET, "") or secrets.token_urlsafe(48)
        logging.getLogger(__name__).warning(
            "JWT_SECRET absent : clé aléatoire générée pour ce processus. "
            "Les jetons API seront invalidés au redémarrage. Définissez JWT_SECRET en production."
        )
    return _ephemeral_jwt_secret


def get_app_base_url() -> str:
    return get_secret("APP_BASE_URL", "http://localhost:5173").rstrip("/")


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
    "claude": ("ANTHROPIC_API_KEY", "ANTHROPIC_API_KEYS"),
    "mistral": ("MISTRAL_API_KEY", "MISTRAL_API_KEYS"),
    "gemini": ("GEMINI_API_KEY", "GEMINI_API_KEYS"),
    "openai": ("OPENAI_API_KEY", "OPENAI_API_KEYS"),
}


def gemini_allowed_by_server() -> bool:
    """See ``services.ai_services.gemini_allowed``."""
    return get_secret("GEMINI_ALLOWED", "") == "1"


def collect_raw_provider_api_keys(provider: str, *, numbered_max: int = 8) -> list[str]:
    """The keys to use now with this provider: none when another service was chosen for the site or the account."""
    from services.ai_services import keys_of, may_answer

    return keys_of(provider, numbered_max=numbered_max) if may_answer(provider) else []


def server_keys(provider: str, *, numbered_max: int = 8) -> list[str]:
    """All the keys of the server for a provider: primary, list, and KEY_2…KEY_N."""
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
    """Admin login pairs from the environment: e-mail + password.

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
