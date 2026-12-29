"""LLM providers (Groq, Claude, Mistral, Gemini, OpenAI): API keys, model selection, calls and fallback.

Extracted from ``app.py``; ``app`` re-exports these names for compatibility.
"""

from __future__ import annotations

from services.runtime import cache_data, cache_resource, session_state
import base64
import contextlib
import contextvars
import functools
import hashlib
import json
import os
import re
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Any
import requests
from config import (
    _as_secret_list,
    collect_raw_provider_api_keys,
    get_secret,
    normalize_secret,
)
from constants import (
    ATS_MATCH_MAX_TOKENS,
    GROQ_RATE_LIMIT_RETRY_SEC,
    LLM_HEDGE_DELAY_SEC,
    MATCH_CALLS_PER_KEY,
    PARALLEL_MATCH_KEYS_PER_PROVIDER,
    PARALLEL_MATCH_MAX_WORKERS,
    PARALLEL_MATCH_NUMBERED_KEY_MAX,
    GEMINI_MODELS_CACHE_TTL_SEC,
)
from services.ai_services import SERVICES
from services.ai_turns import QuotaReached, with_a_turn

PROVIDER_NAMES = {provider: one.name for provider, one in SERVICES.items()}


class GroqRateLimitError(RuntimeError):
    """Groq rate limit — quota org-wide, other models won't help immediately."""


GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_PREFERRED_MODELS = (
    "gemini-2.5-flash",
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash-lite",
    "gemini-3-flash-preview",
)
GEMINI_FALLBACK_MODELS = GEMINI_PREFERRED_MODELS
# Interactions API — modèles 3.x uniquement (2.x renvoie souvent 404)
GEMINI_INTERACTION_MODELS = (
    "gemini-3-flash-preview",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
)
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"
OPENAI_MODEL = "gpt-4o-mini"
CLAUDE_MODEL = "claude-haiku-5-5"
# https://docs.mistral.ai/models/mistral-small-4-0-26-03 (décembre 2026).
MISTRAL_MODEL = "mistral-small-latest"
MISTRAL_API_BASE = "https://api.mistral.ai/v1"
GROQ_MODEL = "openai/gpt-oss-20b"
GROQ_API_BASE = "https://api.groq.com/openai/v1"
# Modèles de texte en production ouverts à tous : https://console.groq.com/docs/models (décembre 2026).
GROQ_PREFERRED_MODELS = (
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
)
GROQ_FALLBACK_MODELS = GROQ_PREFERRED_MODELS
# Uniquement les modèles non-chat (audio, filtres).
GROQ_SKIP_MODEL_SUBSTRINGS = (
    "whisper",
    "embed",
    "guard",
    "distil-whisper",
    "orpheus",
    "canopylabs",
)

GROQ_KEY_PLACEHOLDERS = {
    "",
    "gsk_...",
    "your_api_key",
    "votre_cle",
    "votre_cle_groq",
}

GEMINI_KEY_PLACEHOLDERS = {
    "",
    "votre_cle_gemini",
    "your_api_key",
    "your_gemini_api_key",
    "aiza...",
    "aizasy...",
}
_GEMINI_KEY_PLACEHOLDER_MARKERS = (
    "...",
    "premiere_cle",
    "deuxieme_cle",
    "troisieme_cle",
    "quatrieme_cle",
    "cinquieme_cle",
    "votre_cle",
)


def _split_api_keys(raw: Any) -> list[str]:
    """Parse one or many API keys from a secret (string, list, comma/newline separated)."""
    keys: list[str] = []
    seen: set[str] = set()
    for item in _as_secret_list(raw):
        key = normalize_secret(item)
        if not key or key in seen:
            continue
        seen.add(key)
        keys.append(key)
    return keys


def _is_valid_provider_key(provider: str, key: str) -> bool:
    lower = key.lower()
    if provider == "groq":
        if lower in GROQ_KEY_PLACEHOLDERS or "..." in key or "votre_cle" in lower:
            return False
        return key.startswith("gsk_") and len(key) >= 50
    if provider == "gemini":
        if lower in GEMINI_KEY_PLACEHOLDERS or any(
            marker in lower for marker in _GEMINI_KEY_PLACEHOLDER_MARKERS
        ):
            return False
        return (key.startswith("AIza") and len(key) >= 35) or (
            key.startswith("AQ.") and len(key) >= 20
        )
    if provider == "openai":
        return key.startswith("sk-") and not key.startswith("sk-ant-") and len(key) > 20
    return bool(re.fullmatch(SERVICES[provider].key_shape, key))


def get_provider_api_keys(provider: str) -> list[str]:
    """Return all configured API keys for a provider (primary, list, KEY_2…)."""
    valid: list[str] = []
    seen: set[str] = set()
    for key in collect_raw_provider_api_keys(
        provider,
        numbered_max=PARALLEL_MATCH_NUMBERED_KEY_MAX,
    ):
        if key in seen or not _is_valid_provider_key(provider, key):
            continue
        seen.add(key)
        valid.append(key)
    return valid


def collect_parallel_llm_slots(
    max_per_provider: int = PARALLEL_MATCH_KEYS_PER_PROVIDER,
) -> list[tuple[str, str]]:
    """Every key in use becomes a matching worker."""
    slots: list[tuple[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()
    groq_ok = True
    try:
        groq_ok = not bool(session_state().get("groq_quota_exhausted"))
    except Exception:  # noqa: BLE001 — worker thread has no ScriptRunContext
        groq_ok = True

    ordered_providers = ["gemini"]
    if groq_ok:
        ordered_providers.append("groq")
    ordered_providers += ["claude", "mistral", "openai"]
    for provider in ordered_providers:
        for key in get_provider_api_keys(provider)[:max_per_provider]:
            pair = (provider, key)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            slots.append(pair)

    return slots


def _remember_llm_provider(provider: str) -> None:
    try:
        session_state().llm_backend_active = provider
        session_state().active_llm_provider = PROVIDER_NAMES.get(provider, provider)
    except Exception:  # noqa: BLE001 — worker thread has no ScriptRunContext
        pass


def count_parallel_keys_by_provider() -> dict[str, int]:
    slots = collect_parallel_llm_slots(PARALLEL_MATCH_KEYS_PER_PROVIDER)
    return {
        **{name: sum(1 for provider, _ in slots if provider == name) for name in PROVIDER_NAMES},
        "total": len(slots),
    }


def parallel_match_summary() -> str:
    """Human-readable summary of parallel matching keys."""
    counts = count_parallel_keys_by_provider()
    if counts["total"] == 0:
        return "aucune clé IA"
    parts = [f"{counts[provider]} {name}" for provider, name in PROVIDER_NAMES.items() if counts[provider]]
    workers = min(PARALLEL_MATCH_MAX_WORKERS, counts["total"])
    if counts["total"] == 1:
        return parts[0]
    return f"{counts['total']} clés ({' + '.join(parts)}) · {workers} workers parallèles"


def gemini_key_status() -> tuple[str, str]:
    """Return (status, message) for Gemini API key diagnostics."""
    key = get_secret("GEMINI_API_KEY")
    if not key:
        return "missing", "Clé absente"
    if key.lower() in GEMINI_KEY_PLACEHOLDERS or "votre_cle" in key.lower():
        return "placeholder", "Placeholder détecté — remplacez par une vraie clé"
    if not (key.startswith("AIza") or key.startswith("AQ.")):
        return "invalid", "Format invalide (doit commencer par AIza ou AQ.)"
    if key.startswith("AIza") and len(key) < 35:
        return "invalid", "Clé AIza trop courte (copie incomplète ?)"
    if key.startswith("AQ.") and len(key) < 20:
        return "invalid", "Clé AQ. trop courte (copie incomplète ?)"
    return "ok", "Format OK"


def validate_groq_api_key(key: str = "") -> tuple[bool, str]:
    """Check Groq API key format (does not call the network)."""
    value = normalize_secret(key) if key else get_secret("GROQ_API_KEY")
    if not value:
        return False, "GROQ_API_KEY absente dans les secrets."
    lower = value.lower()
    if lower in GROQ_KEY_PLACEHOLDERS or "..." in value or "votre_cle" in lower:
        return False, "Placeholder détecté — remplacez par une vraie clé `gsk_...`."
    if not value.startswith("gsk_"):
        return False, "Format invalide : la clé Groq doit commencer par `gsk_`."
    if len(value) < 50:
        return False, (
            f"Clé trop courte ({len(value)} caractères) — "
            "recopiez la clé complète depuis console.groq.com/keys."
        )
    return True, "format OK"


def verify_groq_api_key_live() -> tuple[bool, str, list[str], bool]:
    """Validate Groq key format and ping GET /models."""
    format_ok, format_msg = validate_groq_api_key()
    if not format_ok:
        return False, format_msg, [], False

    api_key = get_secret("GROQ_API_KEY")
    try:
        response = requests.get(
            f"{GROQ_API_BASE}/models",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=30,
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"Réseau Groq inaccessible : {exc}", list(GROQ_PREFERRED_MODELS), False

    if response.status_code == 401:
        return False, (
            "Clé Groq refusée (401 Invalid API Key). "
            "Recréez une clé sur console.groq.com/keys, mettez à jour `.env` "
            "puis relancez : docker compose up -d."
        ), [], False

    if not response.ok:
        return (
            False,
            f"Groq API erreur HTTP {response.status_code}.",
            list(GROQ_PREFERRED_MODELS),
            False,
        )

    model_ids = [
        item["id"]
        for item in response.json().get("data", [])
        if not _is_groq_model_skipped(item["id"])
    ]
    if not model_ids:
        return True, "Clé valide — liste modèles vide.", list(GROQ_PREFERRED_MODELS), False
    return True, f"Clé valide — {len(model_ids)} modèle(s) chat.", model_ids, True


def _extract_gemini_text(data: dict[str, Any]) -> str:
    """Parse text from a Gemini generateContent JSON response."""
    candidates = data.get("candidates", [])
    if not candidates:
        block_reason = data.get("promptFeedback", {})
        raise RuntimeError(f"Gemini : réponse vide. {block_reason or data}")

    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(part.get("text", "") for part in parts).strip()
    if not text:
        raise RuntimeError("Gemini n'a renvoyé aucun texte.")
    return text


def is_aq_gemini_key(key: str = "") -> bool:
    """Detect Google authorization keys (AQ.) issued by AI Studio since 2025."""
    value = key.strip() if key else get_secret("GEMINI_API_KEY")
    return value.startswith("AQ.")


def should_use_gemini(**_kwargs: Any) -> bool:
    """Whether a Gemini API key is configured."""
    return bool(get_provider_api_keys("gemini"))


def can_use_gemini_fallback() -> bool:
    """Gemini key present — may be used when Groq quota is hit."""
    return bool(get_provider_api_keys("gemini"))


def calls_per_key() -> int:
    """Calls made at once with each key for one analysis (``LLM_CALLS_PER_KEY``)."""
    asked = os.getenv("LLM_CALLS_PER_KEY", "").strip()
    return min(PARALLEL_MATCH_MAX_WORKERS, max(1, int(asked))) if asked.isdigit() else MATCH_CALLS_PER_KEY


def get_ai_provider_preference() -> str:
    """Legacy secret — analysis always uses automatic provider selection."""
    pref = get_secret("AI_PROVIDER", "auto").lower().strip()
    if pref in {*PROVIDER_NAMES, "auto"}:
        return pref
    return "auto"


def configured_llm_backends() -> dict[str, bool]:
    """Which LLM backends have API keys configured."""
    return {provider: bool(get_provider_api_keys(provider)) for provider in PROVIDER_NAMES}


def get_llm_provider_chain() -> list[str]:
    """Auto order: Groq → Gemini → Claude → Mistral → OpenAI; skips exhausted backends."""
    backends = configured_llm_backends()
    chain: list[str] = []

    sticky = session_state().get("llm_backend_active", "")
    if sticky in PROVIDER_NAMES and backends.get(sticky):
        chain.append(sticky)

    if backends.get("groq") and not session_state().get("groq_quota_exhausted"):
        if "groq" not in chain:
            chain.append("groq")
    for provider in ("gemini", "claude", "mistral", "openai"):
        if backends.get(provider) and provider not in chain:
            chain.append(provider)

    return chain


def resolve_llm_provider() -> str:
    """Primary backend for display — first available in auto chain."""
    chain = get_llm_provider_chain()
    return chain[0] if chain else "none"


def ai_setup_status() -> tuple[bool, str]:
    """Return (ready, message) for AI configuration."""
    backends = configured_llm_backends()
    chain = get_llm_provider_chain()
    labels = [name for name, ok in backends.items() if ok]

    if chain:
        order = " → ".join(PROVIDER_NAMES[p] for p in chain)
        return True, f"Sélection auto IA — ordre de bascule : {order}."

    if labels:
        exhausted = session_state().get("groq_quota_exhausted") and backends.get("groq")
        if exhausted:
            return False, "Quota Groq atteint. Attendez 1–2 minutes."

    return False, (
        "Aucune clé IA. Ajoutez au moins GROQ_API_KEY (gratuit) "
        "dans le fichier `.env` du serveur."
    )


def _chat_completion(
    *,
    api_key: str,
    base_url: str | None,
    model: str,
    system_prompt: str,
    user_prompt: str,
    json_mode: bool = True,
) -> str:
    """Shared chat completion helper for OpenAI-compatible APIs."""
    from openai import OpenAI

    client = OpenAI(api_key=api_key, base_url=base_url)
    kwargs: dict[str, Any] = {
        "model": model,
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}

    try:
        response = client.chat.completions.create(**kwargs)
    except Exception as exc:  # noqa: BLE001
        err = str(exc)
        if "insufficient_quota" in err or "credit_balance" in err:
            raise QuotaReached(
                "Crédits OpenAI épuisés (429). Utilisez Groq gratuit : "
                "console.groq.com/keys → GROQ_API_KEY ",
                spent=True,
            ) from exc
        if "429" in err:
            headers = getattr(getattr(exc, "response", None), "headers", None) or {}
            raise QuotaReached(
                f"HTTP 429 — {err[:250]}", retry_after=_seconds(headers.get("retry-after"))
            ) from exc
        raise

    content = response.choices[0].message.content
    if not content:
        raise RuntimeError("Le modèle IA n'a renvoyé aucun texte.")
    try:
        from services.llm_usage import record_chat_usage

        record_chat_usage(
            provider="openai",
            model=model,
            usage=getattr(response, "usage", None),
            prompt_text=f"{system_prompt}\n{user_prompt}",
            completion_text=content,
        )
    except Exception:  # noqa: BLE001
        pass
    return content


@cache_data(ttl=3600, show_spinner=False)
def fetch_groq_model_ids(api_key_fingerprint: str) -> tuple[list[str], bool]:
    """Fetch live chat model list from Groq API (cached when API responds OK)."""
    models, live, _error = _fetch_groq_models_from_api()
    return models, live


def _fetch_groq_models_from_api() -> tuple[list[str], bool, str]:
    """Return (model_ids, live_from_api, error_message)."""
    ok, message, models, live = verify_groq_api_key_live()
    if not ok:
        return list(GROQ_PREFERRED_MODELS), False, message
    return models, live, ""


def _groq_model_rank(model_id: str) -> tuple[int, str]:
    """Sort key: lower = higher priority."""
    try:
        return GROQ_PREFERRED_MODELS.index(model_id), model_id
    except ValueError:
        pass
    return len(GROQ_PREFERRED_MODELS), model_id


def _is_groq_model_skipped(model_id: str) -> bool:
    """Skip audio, embedding and moderation-only models."""
    lower = model_id.lower()
    if any(token in lower for token in GROQ_SKIP_MODEL_SUBSTRINGS):
        return True
    return False


def build_groq_model_priority(
    live_models: list[str],
    custom_model: str = "",
    *,
    live_from_api: bool = True,
) -> list[str]:
    """Build model try-order from the account's live model list."""
    live_set = set(live_models)
    ordered: list[str] = []

    cached = session_state().get("groq_working_model", "")
    if cached and (not live_from_api or cached in live_set):
        ordered.append(cached)

    if custom_model and (not live_from_api or custom_model in live_set):
        if custom_model in ordered:
            ordered.remove(custom_model)
        ordered.insert(0, custom_model)

    candidates = [
        model
        for model in live_models
        if not _is_groq_model_skipped(model) and (not live_from_api or model in live_set)
    ]
    candidates.sort(key=_groq_model_rank)

    for model in candidates:
        if model not in ordered:
            ordered.append(model)

    if not live_from_api:
        for model in GROQ_PREFERRED_MODELS:
            if model not in ordered:
                ordered.append(model)

    seen: set[str] = set()
    return [m for m in ordered if m and not (m in seen or seen.add(m))]


def _seconds(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


JSON_ONLY = "\n\nIMPORTANT : réponds UNIQUEMENT avec un objet JSON valide, sans markdown."


def _groq_chat_raw(
    model: str,
    system_prompt: str,
    user_prompt: str,
    *,
    api_key: str | None = None,
    max_tokens: int = 1200,
) -> str:
    """Direct HTTP call to Groq chat completions (no json_mode — better compatibility)."""
    groq_key = api_key or get_secret("GROQ_API_KEY")
    payload = {
        "model": model,
        "temperature": 0.1,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt + JSON_ONLY},
            {"role": "user", "content": user_prompt},
        ],
    }
    response = requests.post(
        f"{GROQ_API_BASE}/chat/completions",
        headers={
            "Authorization": f"Bearer {groq_key}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=90,
    )
    if not response.ok:
        message = f"HTTP {response.status_code} — {response.text[:250]}"
        if response.status_code == 429:
            raise QuotaReached(message, retry_after=_seconds(response.headers.get("retry-after")))
        raise RuntimeError(message)

    data = response.json()
    content = data["choices"][0]["message"]["content"]
    if not content:
        raise RuntimeError("Réponse Groq vide.")
    content = content.strip()
    try:
        from services.llm_usage import record_chat_usage

        record_chat_usage(
            provider="groq",
            model=model,
            usage=data.get("usage"),
            prompt_text=f"{system_prompt}\n{user_prompt}",
            completion_text=content,
        )
    except Exception:  # noqa: BLE001
        pass
    return content


def _classify_groq_error(exc: Exception) -> str:
    """Short label for Groq model errors."""
    err = str(exc)
    lower = err.lower()
    if "429" in err or "rate limit" in lower or "limite" in lower:
        return "quota / rate limit"
    if "401" in err or "invalid api key" in lower:
        return "clé API invalide"
    if "404" in err or "n'existe pas" in lower or "does not exist" in lower:
        return "modèle indisponible"
    if "400" in err and ("décommission" in lower or "decommission" in lower or "hors service" in lower):
        return "modèle décommissionné"
    if "400" in err and ("terms" in lower or "conditions" in lower):
        return "conditions d'utilisation non acceptées"
    if "réponse groq vide" in lower or "empty" in lower:
        return "réponse vide"
    return err[:100]


def _is_groq_rate_limit(exc: Exception) -> bool:
    label = _classify_groq_error(exc)
    return "quota" in label or "rate limit" in label or "429" in str(exc)


def call_groq_text(
    system_prompt: str,
    user_prompt: str,
    *,
    api_key: str | None = None,
    max_tokens: int = 1200,
) -> str:
    """Call Groq — uses live account models, caches the first working one."""
    if api_key:
        model = get_secret("GROQ_MODEL") or session_state().get("groq_working_model") or GROQ_MODEL
        # Over its limit, the wait belongs to services/ai_turns.py: it is the same for everyone.
        return _groq_chat_raw(model, system_prompt, user_prompt, api_key=api_key, max_tokens=max_tokens)

    format_ok, format_msg = validate_groq_api_key()
    if not format_ok:
        raise RuntimeError(format_msg)

    live_models, live_from_api, fetch_error = _fetch_groq_models_from_api()
    if fetch_error:
        raise RuntimeError(fetch_error)

    custom_model = get_secret("GROQ_MODEL")
    unique_models = build_groq_model_priority(
        live_models,
        custom_model,
        live_from_api=live_from_api,
    )

    errors: list[str] = []
    invalid_key = 0
    for model in unique_models:
        for attempt in range(2):
            try:
                result = _groq_chat_raw(model, system_prompt, user_prompt)
                session_state().groq_working_model = model
                session_state().active_llm_provider = f"Groq ({model})"
                return result
            except Exception as exc:  # noqa: BLE001
                label = _classify_groq_error(exc)
                if _is_groq_rate_limit(exc):
                    if attempt == 0:
                        time.sleep(GROQ_RATE_LIMIT_RETRY_SEC)
                        continue
                    raise GroqRateLimitError(
                        "Quota Groq atteint (rate limit). Attendez 1–2 minutes "
                        "ou configurez OPENAI_API_KEY en secours."
                    ) from exc
                errors.append(f"{model}: {label}")
                if "clé api invalide" in label or "401" in str(exc):
                    invalid_key += 1
                if session_state().get("groq_working_model") == model:
                    session_state().pop("groq_working_model", None)
                break

    if invalid_key and invalid_key >= len(unique_models):
        raise RuntimeError(
            "Clé Groq refusée (401 Invalid API Key) sur tous les appels.\n\n"
            "La clé du fichier `.env` est invalide, expirée ou révoquée.\n"
            "Recréez une clé sur console.groq.com/keys, mettez à jour `.env` puis relancez : docker compose up -d."
        )

    if not live_from_api:
        raise RuntimeError(
            "Impossible de joindre l'API Groq avec votre clé.\n"
            + "\n".join(errors[:4])
        )

    available = ", ".join(unique_models[:8]) if unique_models else "aucun"
    raise RuntimeError(
        "Aucun modèle Groq utilisable sur votre compte.\n"
        + "\n".join(errors[:8])
        + f"\n\nModèles listés par l'API : {available}.\n"
        "Laissez `GROQ_MODEL` vide pour la détection auto, ou définissez un modèle "
        "de la liste sur console.groq.com/docs/models."
    )


def call_gemini_text(
    system_prompt: str,
    user_prompt: str,
    *,
    api_key: str | None = None,
) -> str:
    """Call Gemini via native REST API."""
    return _gemini_generate_content(
        parts=[{"text": user_prompt}],
        system_prompt=system_prompt,
        api_key=api_key,
    )


def call_openai_text(
    system_prompt: str,
    user_prompt: str,
    *,
    api_key: str | None = None,
) -> str:
    """Call OpenAI chat completions."""
    openai_key = api_key or get_secret("OPENAI_API_KEY")
    if not openai_key:
        raise RuntimeError("OPENAI_API_KEY manquante.")

    return _chat_completion(
        api_key=openai_key,
        base_url=None,
        model=OPENAI_MODEL,
        system_prompt=system_prompt,
        user_prompt=user_prompt,
    )


# Only a ceiling: a long answer in JSON must not be cut, and only the tokens written are billed.
_ANSWER_ROOM = 4096


def _claude_client(api_key: str) -> Any:
    from anthropic import Anthropic

    # Over a limit, the wait belongs to services/ai_turns.py: it is the same for everyone.
    return Anthropic(api_key=api_key, timeout=90.0, max_retries=0)


def claude_key_status(api_key: str) -> int:
    """HTTP status of the free list of models."""
    import anthropic

    try:
        _claude_client(api_key).models.list(limit=1)
    except anthropic.APIStatusError as exc:
        return exc.status_code
    return 200


def _claude_message(
    api_key: str, prompt: str, *, system_prompt: str = "", image_b64: str = "", max_tokens: int = _ANSWER_ROOM
) -> str:
    """One question to Claude Haiku. Thinking is off: it is billed, and these tasks are short and guided."""
    import anthropic

    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    if image_b64:
        content.insert(
            0, {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": image_b64}}
        )
    asked: dict[str, Any] = {
        "model": CLAUDE_MODEL,
        "max_tokens": max(max_tokens, _ANSWER_ROOM),
        "thinking": {"type": "disabled"},
        "messages": [{"role": "user", "content": content}],
    }
    if system_prompt:
        asked["system"] = system_prompt
    try:
        answer = _claude_client(api_key).messages.create(**asked)
    except anthropic.APIStatusError as exc:
        text = str(exc)
        # No credit left, or the spending limit of the account reached.
        spent = exc.status_code == 402 or "credit balance" in text or "usage limits" in text
        if spent or exc.status_code in (429, 529):
            raise QuotaReached(
                f"Claude, limite atteinte : {text[:200]}",
                retry_after=_seconds(exc.response.headers.get("retry-after")),
                spent=spent,
            ) from exc
        raise
    text = "".join(block.text for block in answer.content if block.type == "text").strip()
    _record_usage("claude", CLAUDE_MODEL, answer.usage.input_tokens, answer.usage.output_tokens)
    if answer.stop_reason == "refusal" or not text:
        raise RuntimeError(f"Claude : réponse vide ({answer.stop_reason}).")
    return text


def _mistral_chat(
    api_key: str, prompt: str, *, system_prompt: str = "", image_b64: str = "", max_tokens: int = _ANSWER_ROOM
) -> str:
    """One question to Mistral, on its European address."""
    content: Any = prompt
    if image_b64:
        content = [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": f"data:image/png;base64,{image_b64}"},
        ]
    asked: dict[str, Any] = {
        "model": MISTRAL_MODEL,
        "temperature": 0.1,
        "max_tokens": max(max_tokens, _ANSWER_ROOM),
        "reasoning_effort": "none",
        "messages": [{"role": "user", "content": content}],
    }
    if system_prompt:
        asked["messages"].insert(0, {"role": "system", "content": system_prompt})
        asked["response_format"] = {"type": "json_object"}
    response = requests.post(
        f"{MISTRAL_API_BASE}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}"},
        json=asked,
        timeout=90,
    )
    if not response.ok:
        message = f"Mistral HTTP {response.status_code} — {response.text[:200]}"
        if response.status_code in (402, 429, 503):
            # 402: no credit left, or the budget of the month is spent.
            raise QuotaReached(
                message, retry_after=_seconds(response.headers.get("retry-after")), spent=response.status_code == 402
            )
        raise RuntimeError(message)
    data = response.json()
    text = str(data["choices"][0]["message"]["content"] or "").strip()
    usage = data.get("usage") or {}
    _record_usage("mistral", MISTRAL_MODEL, usage.get("prompt_tokens"), usage.get("completion_tokens"))
    if not text:
        raise RuntimeError("Mistral : réponse vide.")
    return text


def _record_usage(provider: str, model: str, read: Any, written: Any) -> None:
    from services.llm_usage import record_llm_usage

    record_llm_usage(provider=provider, model=model, prompt_tokens=read or 0, completion_tokens=written or 0)


# Groq has no model that reads images among those open to all.
_READS_IMAGES = ("gemini", "claude", "mistral", "openai")


def can_read_images() -> bool:
    return any(get_provider_api_keys(provider) for provider in _READS_IMAGES)


def read_image(prompt: str, image_b64: str) -> str:
    """The text of an image (PNG), read by the first service in use that can. Empty when none could."""
    error: Exception | None = None
    for provider in _READS_IMAGES:
        for key in get_provider_api_keys(provider)[:1]:
            try:
                if provider == "gemini":
                    parts = [{"text": prompt}, {"inline_data": {"mime_type": "image/png", "data": image_b64}}]
                    return _gemini_generate_content(parts=parts, api_key=key)
                if provider == "openai":
                    return call_openai_vision(prompt, image_b64, key)
                return (_claude_message if provider == "claude" else _mistral_chat)(key, prompt, image_b64=image_b64)
            except Exception as exc:  # noqa: BLE001 - the next service may answer
                error = exc
    if error:
        raise RuntimeError(f"Lecture de l'image impossible : {error}") from error
    return ""


def call_openai_vision(ocr_prompt: str, image_b64: str, api_key: str) -> str:
    """OCR a single page via OpenAI vision."""
    from openai import OpenAI

    client = OpenAI(api_key=api_key)
    response = client.chat.completions.create(
        model=OPENAI_MODEL,
        temperature=0.1,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": ocr_prompt},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{image_b64}",
                        },
                    },
                ],
            }
        ],
    )
    content = response.choices[0].message.content
    return (content or "").strip()


_GEMINI_MODELS_CACHE: dict[str, tuple[float, list[str], bool]] = {}
_GEMINI_WORKING_MODEL: dict[str, str] = {}


def _fetch_gemini_models_from_api(api_key: str | None = None) -> tuple[list[str], bool]:
    """List models supporting generateContent for this API key."""
    gemini_key = api_key or get_secret("GEMINI_API_KEY")
    if not gemini_key:
        return list(GEMINI_PREFERRED_MODELS), False

    cached = _GEMINI_MODELS_CACHE.get(gemini_key)
    now = time.time()
    if cached and now - cached[0] < GEMINI_MODELS_CACHE_TTL_SEC:
        return list(cached[1]), cached[2]

    try:
        response = requests.get(
            f"{GEMINI_API_BASE}/models",
            headers={"x-goog-api-key": gemini_key},
            timeout=8,
        )
        if not response.ok:
            return list(GEMINI_PREFERRED_MODELS), False

        model_ids = [
            item["name"].replace("models/", "")
            for item in response.json().get("models", [])
            if "generateContent" in item.get("supportedGenerationMethods", [])
        ]
        if model_ids:
            _GEMINI_MODELS_CACHE[gemini_key] = (now, model_ids, True)
            return model_ids, True
        return list(GEMINI_PREFERRED_MODELS), False
    except Exception:  # noqa: BLE001
        return list(GEMINI_PREFERRED_MODELS), False


def _gemini_model_rank(model_id: str) -> tuple[int, str]:
    try:
        return GEMINI_PREFERRED_MODELS.index(model_id), model_id
    except ValueError:
        pass
    lower = model_id.lower()
    if "2.5-flash-lite" in lower:
        return 5, model_id
    if "2.5-flash" in lower:
        return 3, model_id
    if "3" in lower and "flash" in lower:
        return 8, model_id
    if "flash" in lower:
        return 15, model_id
    return 50, model_id


def build_gemini_model_priority(live_models: list[str], *, live_from_api: bool) -> list[str]:
    """Order Gemini models: preferred that exist on account, then other live models."""
    if not live_from_api:
        return list(GEMINI_PREFERRED_MODELS)

    live_set = set(live_models)
    ordered: list[str] = []
    for model in GEMINI_PREFERRED_MODELS:
        if model in live_set:
            ordered.append(model)
    rest = sorted(
        [m for m in live_models if m not in ordered and "embed" not in m.lower()],
        key=_gemini_model_rank,
    )
    ordered.extend(rest)
    for model in GEMINI_PREFERRED_MODELS:
        if model not in ordered:
            ordered.append(model)
    seen: set[str] = set()
    return [m for m in ordered if m and not (m in seen or seen.add(m))]


def _gemini_supports_interactions(model: str) -> bool:
    lower = model.lower()
    return any(token in lower for token in ("gemini-3", "gemini-3.")) or model in GEMINI_INTERACTION_MODELS


@contextlib.contextmanager
def _gemini_isolated_credentials():
    """Avoid mixing Application Default Credentials with API-key auth (AQ. keys)."""
    saved: dict[str, str] = {}
    for var in (
        "GOOGLE_APPLICATION_CREDENTIALS",
        "GCLOUD_PROJECT",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_GENAI_USE_VERTEXAI",
    ):
        if var in os.environ:
            saved[var] = os.environ.pop(var)
    try:
        yield
    finally:
        os.environ.update(saved)


@cache_resource(show_spinner=False)
def _cached_gemini_client(api_key_fingerprint: str, api_key: str):
    """Singleton Gemini SDK client per API key."""
    from google import genai
    from google.genai import types

    return genai.Client(
        api_key=api_key,
        vertexai=False,
        # Milliseconds. Without a limit, a call left without answer would keep its turn for ever.
        http_options=types.HttpOptions(api_version="v1beta", timeout=120_000),
    )


def _gemini_client_for_key(api_key: str):
    fp = hashlib.sha256(api_key.encode()).hexdigest()[:16]
    return _cached_gemini_client(fp, api_key)


def _gemini_client():
    api_key = get_secret("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY manquante.")
    return _gemini_client_for_key(api_key)


def _parts_to_sdk(parts: list[dict[str, Any]]) -> list[Any]:
    from google.genai import types

    sdk_parts: list[Any] = []
    for part in parts:
        if "text" in part:
            sdk_parts.append(types.Part.from_text(text=part["text"]))
        elif "inline_data" in part:
            inline = part["inline_data"]
            sdk_parts.append(
                types.Part.from_bytes(
                    data=base64.standard_b64decode(inline["data"]),
                    mime_type=inline["mime_type"],
                )
            )
    return sdk_parts


def _parts_to_interaction_input(parts: list[dict[str, Any]]) -> Any:
    """Build Interactions API input (text + optional image)."""
    interaction_input: list[dict[str, Any]] = []
    for part in parts:
        if "text" in part:
            interaction_input.append({"type": "text", "text": part["text"]})
        elif "inline_data" in part:
            inline = part["inline_data"]
            interaction_input.append(
                {
                    "type": "image",
                    "data": inline["data"],
                    "mime_type": inline.get("mime_type", "image/png"),
                }
            )
    if len(interaction_input) == 1 and interaction_input[0]["type"] == "text":
        return interaction_input[0]["text"]
    return interaction_input


def _gemini_via_interactions(
    parts: list[dict[str, Any]],
    system_prompt: str | None,
    model: str,
) -> tuple[str | None, str | None]:
    """Try Gemini Interactions API (Gemini 3.x models only)."""
    try:
        with _gemini_isolated_credentials():
            client = _gemini_client()
            kwargs: dict[str, Any] = {
                "model": model,
                "input": _parts_to_interaction_input(parts),
            }
            if system_prompt:
                kwargs["system_instruction"] = system_prompt
            interaction = client.interactions.create(**kwargs)
            output = getattr(interaction, "output_text", None)
            if output and str(output).strip():
                return str(output).strip(), None
            return None, f"{model}/Interactions: réponse vide"
    except Exception as exc:  # noqa: BLE001
        return None, f"{model}/Interactions: {str(exc)[:160]}"


def _gemini_is_quota_error(err: str) -> bool:
    lower = (err or "").lower()
    return any(
        token in lower
        for token in ("429", "resource_exhausted", "quota", "rate limit", "rate_limit")
    )


def _gemini_failure(label: str, exc_or_text: Any, limit: int) -> str:
    """Short error; what Google says about the wait comes first, before the text is cut."""
    text = str(exc_or_text)
    hint = ""
    if _gemini_is_quota_error(text):
        asked = re.search(r"retry(?:Delay)?[\"']?(?: in |\s*:\s*[\"'])(\d+(?:\.\d+)?)s", text)
        if "PerDay" in text:
            hint = "[quota day] "
        elif asked:
            hint = f"[quota {asked[1]}s] "
    return f"{label}: {hint}{text[:limit]}"


def _gemini_quota_reached(message: str, errors: list[str]) -> QuotaReached:
    """The shortest wait among the models: each one has its own limit."""
    waits = [float(asked) for error in errors for asked in re.findall(r"\[quota ([\d.]+)s\]", error)]
    minute = [error for error in errors if _gemini_is_quota_error(error) and "[quota day]" not in error]
    return QuotaReached(message, retry_after=min(waits, default=None), spent=not minute)


def _gemini_via_sdk(
    parts: list[dict[str, Any]],
    system_prompt: str | None,
    model: str,
    *,
    api_key: str,
) -> tuple[str | None, str | None]:
    """Try Gemini generateContent via google-genai SDK."""
    try:
        from google.genai import types

        with _gemini_isolated_credentials():
            client = _gemini_client_for_key(api_key)
            config = types.GenerateContentConfig(temperature=0.2)
            if system_prompt:
                config.system_instruction = system_prompt
            response = client.models.generate_content(
                model=model,
                contents=_parts_to_sdk(parts),
                config=config,
            )
            if response.text:
                try:
                    from services.llm_usage import record_llm_usage, usage_from_gemini_payload

                    prompt_n, completion_n, total_n = usage_from_gemini_payload(response)
                    record_llm_usage(
                        provider="gemini",
                        model=model,
                        prompt_tokens=prompt_n,
                        completion_tokens=completion_n,
                        total_tokens=total_n,
                        prompt_text=system_prompt or "",
                        completion_text=response.text.strip(),
                    )
                except Exception:  # noqa: BLE001
                    pass
                return response.text.strip(), None
            return None, f"{model}/SDK: réponse vide"
    except Exception as exc:  # noqa: BLE001
        return None, _gemini_failure(f"{model}/SDK", exc, 160)


def _gemini_via_rest(
    parts: list[dict[str, Any]],
    system_prompt: str | None,
    model: str,
    *,
    api_key: str,
) -> tuple[str | None, str | None]:
    """Try Gemini REST generateContent (AIza and AQ. keys via x-goog-api-key)."""
    if not api_key:
        return None, "REST: clé absente"

    url = f"{GEMINI_API_BASE}/models/{model}:generateContent"
    payload: dict[str, Any] = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": 0.2},
    }
    if system_prompt:
        payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

    header_attempts: list[dict[str, str]] = [
        {"Content-Type": "application/json", "x-goog-api-key": api_key},
    ]
    if is_aq_gemini_key(api_key):
        header_attempts.append(
            {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            }
        )

    last_error = ""
    for headers in header_attempts:
        try:
            response = requests.post(url, json=payload, headers=headers, timeout=90)
            if response.ok:
                data = response.json()
                text = _extract_gemini_text(data)
                try:
                    from services.llm_usage import record_llm_usage, usage_from_gemini_payload

                    prompt_n, completion_n, total_n = usage_from_gemini_payload(data)
                    record_llm_usage(
                        provider="gemini",
                        model=model,
                        prompt_tokens=prompt_n,
                        completion_tokens=completion_n,
                        total_tokens=total_n,
                        prompt_text=system_prompt or "",
                        completion_text=text,
                    )
                except Exception:  # noqa: BLE001
                    pass
                return text, None
            last_error = _gemini_failure(f"HTTP {response.status_code}", response.text, 120)
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc)[:120]

    return None, f"{model}/REST: {last_error}"


def _gemini_generate_content(
    parts: list[dict[str, Any]],
    system_prompt: str | None = None,
    *,
    api_key: str | None = None,
) -> str:
    """Call Gemini — supports AIza and AQ. authorization keys."""
    gemini_key = api_key or get_secret("GEMINI_API_KEY")
    if not gemini_key:
        raise RuntimeError("GEMINI_API_KEY manquante.")

    key_label = "AQ." if is_aq_gemini_key(gemini_key) else "AIza"
    key_fp = hashlib.sha256(gemini_key.encode()).hexdigest()[:20]
    working = _GEMINI_WORKING_MODEL.get(key_fp)
    if working:
        models_to_try = [working] + [
            model for model in GEMINI_PREFERRED_MODELS if model != working
        ]
    else:
        models_to_try = list(GEMINI_PREFERRED_MODELS)

    errors: list[str] = []
    refusals: list[str] = []
    quota_hit = False
    for model in models_to_try:
        text, err = _gemini_via_sdk(parts, system_prompt, model, api_key=gemini_key)
        if text:
            _GEMINI_WORKING_MODEL[key_fp] = model
            if not api_key:
                session_state().active_llm_provider = f"Gemini ({model}, SDK, {key_label})"
            return text
        if err:
            if _gemini_is_quota_error(err):
                quota_hit = True
                if working == model:
                    _GEMINI_WORKING_MODEL.pop(key_fp, None)
                refusals.append(err)
                errors.append(f"{model}: quota / 429")
                continue
            errors.append(err)

        text, err = _gemini_via_rest(parts, system_prompt, model, api_key=gemini_key)
        if text:
            _GEMINI_WORKING_MODEL[key_fp] = model
            if not api_key:
                session_state().active_llm_provider = f"Gemini ({model}, REST, {key_label})"
            return text
        if err:
            if _gemini_is_quota_error(err):
                quota_hit = True
                if working == model:
                    _GEMINI_WORKING_MODEL.pop(key_fp, None)
                refusals.append(err)
                errors.append(f"{model}: quota / 429")
                continue
            errors.append(err)

    if quota_hit:
        for model in (
            "gemini-2.5-flash-lite",
            "gemini-2.0-flash-lite",
            "gemini-2.5-flash",
        ):
            if model in models_to_try[:1]:
                continue
            text, err = _gemini_via_rest(parts, system_prompt, model, api_key=gemini_key)
            if text:
                _GEMINI_WORKING_MODEL[key_fp] = model
                return text
            if err:
                errors.append(err)

    if not working:
        live_models, live_from_api = _fetch_gemini_models_from_api(gemini_key)
        extra = [
            model
            for model in build_gemini_model_priority(live_models, live_from_api=live_from_api)
            if model not in models_to_try
        ]
        for model in extra[:4]:
            text, err = _gemini_via_rest(parts, system_prompt, model, api_key=gemini_key)
            if text:
                _GEMINI_WORKING_MODEL[key_fp] = model
                return text
            if err:
                errors.append(err)

    if quota_hit:
        raise _gemini_quota_reached(f"Gemini 429 : quota atteint (clé {key_label}).", refusals)

    available = ", ".join(models_to_try[:6]) if models_to_try else "aucun"
    raise RuntimeError(
        f"Connexion Gemini impossible (clé {key_label}).\n"
        + "\n".join(errors[:6])
        + f"\n\nModèles testés : {available}.\n"
        "Vérifiez aistudio.google.com/apikey — activez Generative Language API "
        "sur votre projet Google Cloud."
    )


def test_gemini_connection() -> tuple[bool, str]:
    """Quick Gemini connectivity check (AIza or AQ. keys)."""
    status, message = gemini_key_status()
    if status != "ok":
        return False, message
    try:
        reply = _gemini_generate_content(
            parts=[{"text": 'Réponds uniquement: {"status":"OK"}'}],
            system_prompt="Réponds en JSON valide uniquement.",
        )
        return True, f"Connexion OK — {reply[:40]}"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:400]


def test_groq_connection() -> tuple[bool, str]:
    key_ok, key_msg, _models, live = verify_groq_api_key_live()
    if not key_ok:
        return False, key_msg
    try:
        reply = call_groq_text('Réponds en JSON.', '{"status":"OK"}')
        prefix = "Connexion OK"
        if live:
            prefix += " (modèles API vérifiés)"
        return True, f"{prefix} — {reply[:40]}"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:400]


def test_openai_connection() -> tuple[bool, str]:
    """Quick OpenAI connectivity check."""
    try:
        reply = call_openai_text(
            "Réponds uniquement en JSON.", '{"status":"OK"}'
        )
        return True, f"Connexion OK — {reply[:40]}"
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:300]


def test_ai_connection() -> tuple[bool, str, str]:
    """Test auto LLM chain — returns (ok, message, provider label)."""
    ready, status_msg = ai_setup_status()
    if not ready:
        return False, status_msg, "—"

    try:
        reply = call_llm('Réponds en JSON.', '{"status":"OK"}')
        label = session_state().get("active_llm_provider", "Auto")
        return True, f"Connexion OK — {reply[:40]}", label
    except RuntimeError as exc:
        session_state().pop("llm_backend_active", None)
        return False, str(exc)[:400], "—"


# ---------------------------------------------------------------------------
# LLM helpers (Gemini or OpenAI)
# ---------------------------------------------------------------------------


def _parse_json_response(raw: str) -> dict[str, Any]:
    """Extract and parse JSON from an LLM response (tolerates markdown / extra text)."""
    if not raw or not raw.strip():
        raise json.JSONDecodeError("Réponse vide", raw or "", 0)

    text = raw.strip()

    if "```" in text:
        fenced = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL | re.IGNORECASE)
        if fenced:
            text = fenced.group(1).strip()

    candidates = [text]
    start, end = text.find("{"), text.rfind("}")
    if start >= 0 and end > start:
        candidates.append(text[start : end + 1])

    last_error: json.JSONDecodeError | None = None
    for candidate in candidates:
        for variant in (candidate, re.sub(r",\s*([}\]])", r"\1", candidate)):
            try:
                parsed = json.loads(variant)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError as exc:
                last_error = exc
                continue

    raise last_error or json.JSONDecodeError("JSON introuvable", raw, 0)


def _call_llm_backend(
    provider: str,
    system_prompt: str,
    user_prompt: str,
    *,
    api_key: str | None = None,
    max_tokens: int = 1200,
) -> str:
    """Invoke a single LLM backend by id."""
    keys = [api_key] if api_key else get_provider_api_keys(provider)
    if not keys:
        raise RuntimeError(f"Clé {PROVIDER_NAMES.get(provider, provider)} absente des secrets.")

    last_error = ""
    for index, key in enumerate(keys):
        try:
            if provider == "groq":
                if index == 0 and not api_key:
                    session_state().active_llm_provider = "Groq"
                text = call_groq_text(
                    system_prompt,
                    user_prompt,
                    api_key=key,
                    max_tokens=max_tokens,
                )
            elif provider == "gemini":
                if index == 0 and not api_key:
                    session_state().active_llm_provider = "Gemini"
                text = call_gemini_text(system_prompt, user_prompt, api_key=key)
            elif provider == "openai":
                if index == 0 and not api_key:
                    session_state().active_llm_provider = "OpenAI"
                text = call_openai_text(system_prompt, user_prompt, api_key=key)
            elif provider == "claude":
                text = _claude_message(key, user_prompt, system_prompt=system_prompt + JSON_ONLY, max_tokens=max_tokens)
            elif provider == "mistral":
                text = _mistral_chat(key, user_prompt, system_prompt=system_prompt + JSON_ONLY, max_tokens=max_tokens)
            else:
                raise RuntimeError(f"Moteur IA inconnu : {provider}")
            if text and str(text).strip():
                return text
            last_error = f"{provider} : réponse vide"
        except GroqRateLimitError:
            raise
        except Exception as exc:  # noqa: BLE001
            if api_key and isinstance(exc, QuotaReached):
                raise
            last_error = f"{provider} : {str(exc)[:160]}"
            continue
    raise RuntimeError(last_error or f"{provider} indisponible")


def call_llm_direct(
    provider: str,
    system_prompt: str,
    user_prompt: str,
    *,
    api_key: str,
    max_tokens: int = ATS_MATCH_MAX_TOKENS,
) -> str:
    """Thread-safe LLM call with an explicit provider/key (parallel matching)."""
    return _call_llm_backend(
        provider,
        system_prompt,
        user_prompt,
        api_key=api_key,
        max_tokens=max_tokens,
    )


def _append_llm_switch_notice(from_provider: str, to_provider: str, reason: str) -> None:
    labels = PROVIDER_NAMES
    session_state().setdefault("analysis_notices", []).append(
        {
            "level": "warning",
            "text": (
                f"{labels.get(from_provider, from_provider)} indisponible ({reason}) — "
                f"bascule sur {labels.get(to_provider, to_provider)}."
            ),
        }
    )
    try:
        from services.admin_events import record_llm_quota

        record_llm_quota(provider=from_provider, reason=reason, switched_to=to_provider)
    except Exception:  # noqa: BLE001
        pass


def _slots_one_provider_after_another(slots: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """First key of each provider, then second keys: a provider out of quota is skipped fast."""
    rank: dict[str, int] = {}
    keyed: list[tuple[int, int, tuple[str, str]]] = []
    for position, slot in enumerate(slots):
        nth = rank.get(slot[0], 0)
        rank[slot[0]] = nth + 1
        keyed.append((nth, position, slot))
    return [slot for _nth, _position, slot in sorted(keyed)]


def call_llm(system_prompt: str, user_prompt: str, *, max_tokens: int = 1200) -> str:
    """Ask one configured key; use the next one only on failure or when it is slow.

    Every key asked is billed for the whole prompt, so the same question is not
    sent to all of them at once. A key that has not answered after
    ``LLM_HEDGE_DELAY_SEC`` gets a backup, and the first reply wins. When every key
    is busy or over its limit, the call waits for its turn (services/ai_turns.py).
    """
    all_slots = _slots_one_provider_after_another(collect_parallel_llm_slots())
    if not all_slots:
        raise RuntimeError(
            "Aucune clé IA utilisable. Ajoutez-en une dans l’espace administrateur, onglet « Service d’IA »."
        )

    errors: list[str] = []
    # Another key to turn to: a busy one is not waited for.
    max_wait: Any = 0 if len(all_slots) > 1 else "usual"

    def _ask(slot: tuple[str, str]) -> str:
        provider, key = slot
        return call_llm_direct(provider, system_prompt, user_prompt, api_key=key, max_tokens=max_tokens)

    def _first_reply(slots: list[tuple[str, str]]) -> str | None:
        waiting = list(slots)
        running: dict[Any, str] = {}
        executor = ThreadPoolExecutor(max_workers=max(1, len(slots)))

        def _start_next() -> None:
            if not waiting:
                return
            slot = waiting.pop(0)
            # copy_context: token usage stays attached to the candidate.
            future = executor.submit(
                contextvars.copy_context().run,
                functools.partial(with_a_turn, [slot], _ask, max_wait=max_wait),
            )
            running[future] = slot[0]

        try:
            _start_next()
            while running:
                done, _pending = wait(
                    running,
                    timeout=LLM_HEDGE_DELAY_SEC if waiting else None,
                    return_when=FIRST_COMPLETED,
                )
                if not done:
                    _start_next()
                    continue
                for future in done:
                    provider = running.pop(future)
                    try:
                        result = future.result()
                    except GroqRateLimitError:
                        try:
                            session_state().groq_quota_exhausted = True
                        except Exception:  # noqa: BLE001
                            pass
                        errors.append("Groq : quota / rate limit")
                        try:
                            from services.admin_events import record_llm_quota

                            record_llm_quota(provider="groq", reason="quota / rate limit")
                        except Exception:  # noqa: BLE001
                            pass
                    except Exception as exc:  # noqa: BLE001
                        errors.append(f"{provider} : {str(exc)[:120]}")
                    else:
                        if result:
                            _remember_llm_provider(provider)
                            return result
                    _start_next()
            return None
        finally:
            # Do not wait for a slower key once a reply is in.
            executor.shutdown(wait=False, cancel_futures=True)

    result = _first_reply(all_slots)
    if result:
        return result

    joined = " ".join(errors).lower()
    if any(marker in joined for marker in ("429", "resource_exhausted", "quota", "rate limit")):
        try:
            result = with_a_turn(all_slots, _ask)
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc)[:120])
        else:
            if result:
                return result

    # Technical, for the logs and the administrator: ``public_llm_error`` writes what the candidate reads.
    raise RuntimeError("\n".join(errors[:4]) or "Aucun moteur IA disponible")
