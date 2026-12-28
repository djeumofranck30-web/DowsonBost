"""User-facing LLM failure messages — never the raw text of an engine."""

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


def public_llm_error(exc: BaseException | str, otherwise: str = "api.ai_unavailable") -> str:
    """What the candidate reads: a cause they can understand, never the technical text.

    That text may name the keys of the server; it stays in the logs and in the administrator's journal.
    """
    lower = str(exc or "").lower()
    if any(marker in lower for marker in _QUOTA_MARKERS):
        return t("api.ai_quota")
    if re.search(r"(?:réponse|reponse)[\w ]* vide|aucun texte", lower):
        return t("api.ai_empty")
    return t(otherwise)
