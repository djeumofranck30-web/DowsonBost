"""User-facing LLM failure messages — never dump raw SDK JSON."""

from __future__ import annotations

import re

from i18n import t

_QUOTA_MARKERS = (
    "429",
    "resource_exhausted",
    "insufficient_quota",
    "quota",
    "rate limit",
    "rate_limit",
    "limite ia",
    "limite atteinte",
)
_UNAVAILABLE_MARKERS = _QUOTA_MARKERS + (
    "aucun moteur",
    "absente des secrets",
    "absente dans les secrets",
    "réponse groq vide",
    "reponse groq vide",
    "connexion gemini impossible",
    "réponse vide",
    "reponse vide",
)


def is_llm_unavailable_error(exc: BaseException | str) -> bool:
    text = str(exc or "").lower()
    return any(marker in text for marker in _UNAVAILABLE_MARKERS)


def public_llm_error(exc: BaseException | str) -> str:
    """Short message suitable for UI error banners."""
    raw = str(exc or "").strip()
    lower = raw.lower()
    if any(marker in lower for marker in _QUOTA_MARKERS):
        return t("api.ai_quota")
    if "absente" in lower and "groq" in lower:
        return t("api.ai_no_key")
    if "vide" in lower:
        return t("api.ai_empty")
    cleaned = re.sub(r"\{.*", "", raw, flags=re.S)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .:")
    if not cleaned:
        return t("api.ai_unavailable")
    return cleaned[:220]
