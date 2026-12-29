"""Which AI service answers, and with which key: chosen by the owner in the administration space.

A key saved there comes before the one of the server (``GROQ_API_KEY``...). It is stored encrypted with a value drawn
from ``JWT_SECRET``: a stolen database or backup is not enough to read it. Nothing here ever gives a key back to the
interface, only its last four characters.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from datetime import datetime, timezone
from typing import Any, NamedTuple

import requests
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from config import gemini_allowed_by_server, get_jwt_secret, jwt_secret_is_permanent, server_keys
from database import adapt_sql, connect
from observability import get_logger
from persistence import init_persistence_tables
from services.llm_usage import current_usage_user_id

logger = get_logger(__name__)


class AiServiceError(ValueError):
    """Refused change; the message is for the administrator."""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


class Service(NamedTuple):
    name: str
    # As the privacy page writes it.
    legal_name: str
    model: str
    in_europe: bool
    keys_page: str
    # Free list of models, asked to check a key. Empty: asked with the library of the service.
    models_address: str
    # What a key of this service looks like.
    key_shape: str
    note: str


SERVICES: dict[str, Service] = {
    "groq": Service(
        "Groq", "Groq", "gpt-oss-20b", False, "https://console.groq.com/keys",
        "https://api.groq.com/openai/v1/models", r"gsk_\S{46,}",
        "Très rapide et peu cher. Activez « Zero Data Retention » dans sa console.",
    ),
    "claude": Service(
        "Claude", "Claude (Anthropic)", "Claude Haiku 5.5", False, "https://platform.claude.com/settings/keys",
        "", r"sk-ant-(?!admin)\S{20,}",
        "Lit aussi les CV scannés. Textes effacés sous 30 jours.",
    ),
    "mistral": Service(
        "Mistral", "Mistral", "Mistral Small", True, "https://console.mistral.ai/api-keys",
        "https://api.mistral.ai/v1/models", r"(?!gsk_|sk-|AIza|AQ\.)[A-Za-z0-9_-]{24,}",
        "Service français. Lit aussi les CV scannés. Coupez « Anonymous improvement data » dans sa console.",
    ),
    "gemini": Service(
        "Gemini", "Google (Gemini)", "Gemini 2.5 Flash", False, "https://aistudio.google.com/apikey",
        "https://generativelanguage.googleapis.com/v1beta/models", r"AIza\S{31,}|AQ\.\S{17,}",
        "Lit aussi les CV scannés. Interdit par Google sur un site ouvert aux moins de 18 ans.",
    ),
    "openai": Service(
        "OpenAI", "OpenAI", "gpt-4o-mini", False, "https://platform.openai.com/api-keys",
        "https://api.openai.com/v1/models", r"sk-(?!ant-)\S{18,}",
        "Lit aussi les CV scannés.",
    ),
}
_KEY = "ai_services"
CACHE_SEC = 5.0

_cache: tuple[float, dict[str, Any]] | None = None
_lock = threading.Lock()


def forget() -> None:
    global _cache
    _cache = None


# --- What is saved ---


def _read(conn: Any) -> dict[str, Any]:
    row = conn.execute(adapt_sql("SELECT value FROM admin_settings WHERE name = ?"), (_KEY,)).fetchone()
    return {"active": "", "adults_only": False, "mistral_no_training": False, "keys": {}} | (json.loads(row["value"]) if row else {})


def saved() -> dict[str, Any]:
    global _cache
    known = _cache
    if known and time.monotonic() - known[0] < CACHE_SEC:
        return known[1]
    try:
        init_persistence_tables()
        with connect() as conn:
            found = _read(conn)
    except Exception:
        if not known:
            raise
        # The database is away for a moment: the choice stays, it never falls back to another service.
        found = known[1]
    _cache = (time.monotonic(), found)
    return found


def _change(edit: Any) -> None:
    init_persistence_tables()
    # One change at a time: everything lives in the same row.
    with _lock, connect() as conn:
        known = _read(conn)
        edit(known)
        conn.execute(
            adapt_sql(
                "INSERT INTO admin_settings (name, value) VALUES (?, ?) ON CONFLICT (name) DO UPDATE SET value = excluded.value"
            ),
            (_KEY, json.dumps(known)),
        )
    forget()


def _cipher() -> AESGCM:
    return AESGCM(hmac.new(get_jwt_secret().encode(), b"ai-service-keys", hashlib.sha256).digest())


def _lock_up(service: str, key: str) -> str:
    nonce = secrets.token_bytes(12)
    return base64.b64encode(nonce + _cipher().encrypt(nonce, key.encode(), service.encode())).decode()


def _open_up(service: str, locked: str) -> str:
    """Empty when ``JWT_SECRET`` has changed since: the key must be given again."""
    try:
        raw = base64.b64decode(locked)
        return _cipher().decrypt(raw[:12], raw[12:], service.encode()).decode()
    except (InvalidTag, ValueError):
        logger.error("The saved key of %s cannot be read: JWT_SECRET has changed", service)
        return ""


# --- What the calls to the AI ask ---


def imposed_service(user_id: int | None) -> str:
    """The only service allowed for this account, or an empty text.

    No other service is ever asked for that account, even when this one has no key or does not answer.
    An exception raised here stops the call: a minor without the agreement of a parent (``services.minors``).
    """
    from services.minors import service_for

    return service_for(user_id)


def gemini_allowed() -> bool:
    """Google forbids the Gemini API in a site open to people under 18, and DowsonBost starts at 16."""
    return gemini_allowed_by_server() or bool(saved()["adults_only"])


def may_answer(service: str) -> bool:
    """Whether this service may receive the texts of the account being served."""
    imposed = imposed_service(current_usage_user_id())
    if imposed:
        return service == imposed
    if service == "gemini" and not gemini_allowed():
        return False
    return saved()["active"] in ("", service)


def keys_of(service: str, *, numbered_max: int = 8) -> list[str]:
    one = saved()["keys"].get(service)
    key = _open_up(service, one["locked"]) if one else ""
    return [key] if key else server_keys(service, numbered_max=numbered_max)


# --- The page of the administrator ---


def for_admin() -> dict[str, Any]:
    known = saved()
    services = []
    for service, one in SERVICES.items():
        mine = known["keys"].get(service)
        keys = keys_of(service)
        readable = bool(mine and _open_up(service, mine["locked"]))
        services.append(
            {
                "id": service, "name": one.name, "model": one.model, "in_europe": one.in_europe,
                "keys_page": one.keys_page, "note": one.note,
                # admin: saved here; server: from the .env file; lost: saved here, unreadable.
                "key": "admin" if readable else "lost" if mine else "server" if keys else "",
                "ends_with": keys[0][-4:] if keys else "",
                "since": mine["since"] if mine else "", "by": mine["by"] if mine else "",
                "used": bool(keys) and may_answer(service),
            }
        )
    return {
        "active": known["active"], "adults_only": gemini_allowed(), "services": services,
        "mistral_no_training": known["mistral_no_training"], "can_save": jwt_secret_is_permanent(),
    }


def _known(service: str) -> Service:
    if service not in SERVICES:
        raise AiServiceError("Service d’IA inconnu.", status=404)
    return SERVICES[service]


def clean_key(service: str, key: str) -> str:
    """The key without what a copy adds around it. Refused when it is not one of this service."""
    one = _known(service)
    if not jwt_secret_is_permanent():
        raise AiServiceError("Remplissez d’abord JWT_SECRET sur le serveur : il sert à chiffrer les clés.", status=503)
    key = key.strip().strip("\"'")
    if len(key) <= 300 and key.isascii() and re.fullmatch(one.key_shape, key):
        return key
    owner = next((other.name for name, other in SERVICES.items() if name not in (service, "mistral") and re.fullmatch(other.key_shape, key)), "")
    if owner:
        raise AiServiceError(f"Cette clé ressemble à une clé {owner}, pas à une clé {one.name}.")
    raise AiServiceError(f"Ce n’est pas une clé {one.name} complète. Recopiez-la en entier depuis {one.keys_page}.")


def save_key(service: str, key: str, by: str) -> str:
    """``key`` comes from ``clean_key``. Returns the line of the journal."""
    line = {"locked": _lock_up(service, key), "since": datetime.now(timezone.utc).replace(microsecond=0).isoformat(), "by": by}
    _change(lambda known: known["keys"].update({service: line}))
    return f"{_known(service).name}, clé finissant par {key[-4:]}"


def check_removal(service: str) -> str:
    """Name of the service, when its key can go."""
    name = _known(service).name
    if service not in saved()["keys"]:
        raise AiServiceError("Aucune clé enregistrée ici pour ce service.", status=404)
    if saved()["active"] == service and not server_keys(service):
        raise AiServiceError(f"{name} est le service utilisé : choisissez-en un autre avant de retirer sa clé.", status=409)
    return name


def remove_key(service: str) -> str:
    name = check_removal(service)
    _change(lambda known: known["keys"].pop(service, None))
    return name


def check_choice(service: str, adults_only: bool) -> str:
    """Name of the choice, when it is possible. ``service``: empty for every service that has a key."""
    name = _known(service).name if service else "Tous les services qui ont une clé"
    if service and not keys_of(service):
        raise AiServiceError(f"Ajoutez d’abord une clé {name}.", status=409)
    if service == "gemini" and not (adults_only or gemini_allowed_by_server()):
        raise AiServiceError("Google interdit Gemini sur un site ouvert aux moins de 18 ans. Confirmez que le vôtre est réservé aux adultes.", status=409)
    return name


def choose(service: str, adults_only: bool) -> str:
    """Returns the line of the journal."""
    name = check_choice(service, adults_only)
    # Confirmed for Gemini only: another choice takes it back, and Gemini is out again.
    _change(lambda known: known.update(active=service, adults_only=service == "gemini" and adults_only))
    return name


OK, REFUSED, NO_CREDIT, BUSY, AWAY = "ok", "refused", "no_credit", "busy", "away"
_RESULTS = {
    OK: "{name} répond, la clé fonctionne.",
    REFUSED: "{name} refuse cette clé. Vérifiez qu’elle est entière et toujours active.",
    NO_CREDIT: "La clé est bonne, mais le compte {name} n’a plus de crédit ou a atteint sa limite.",
    BUSY: "La clé est bonne, mais {name} demande d’attendre un peu : trop de demandes à la minute.",
    AWAY: "{name} ne répond pas pour le moment. Réessayez dans quelques minutes.",
}


def result_text(service: str, result: str) -> str:
    return _RESULTS[result].format(name=_known(service).name)


def say_no_training(confirmed: bool) -> str:
    """Whether the owner turned off, at Mistral, the reuse of what it receives. Parents read it before they agree."""
    _change(lambda known: known.update(mistral_no_training=confirmed))
    return "Réutilisation des textes coupée chez Mistral" if confirmed else "Réutilisation des textes possible chez Mistral"


def try_key(service: str, key: str = "") -> str:
    """Ask the service a very short question. Never raises, and never repeats what the service says of the key."""
    _known(service)
    key = key or next(iter(keys_of(service)), "")
    if not key:
        raise AiServiceError("Ajoutez d’abord une clé.", status=409)
    from services.ai_turns import QuotaReached
    from services.llm import call_llm_direct

    try:
        status = _status_of(service, key)
        if status in (400, 401, 403):
            return REFUSED
        call_llm_direct(service, "Réponds en JSON.", '{"status": "OK"}', api_key=key, max_tokens=300)
    except QuotaReached as exc:
        return NO_CREDIT if exc.spent else BUSY
    except Exception as exc:  # noqa: BLE001 - network, or a refusal explained in the logs
        logger.warning("Trial of the key of %s failed: %s", service, type(exc).__name__)
        return AWAY
    return OK


def _status_of(service: str, key: str) -> int:
    """The list of models is free, and refuses a wrong key in the same way everywhere."""
    if service == "claude":
        from services.llm import claude_key_status

        return claude_key_status(key)
    headers = {"x-goog-api-key": key} if service == "gemini" else {"Authorization": f"Bearer {key}"}
    return requests.get(SERVICES[service].models_address, headers=headers, timeout=15).status_code
