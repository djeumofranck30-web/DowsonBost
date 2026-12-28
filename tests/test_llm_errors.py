"""User-facing LLM error messages must stay short and JSON-free."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from i18n import t
from services.llm_errors import is_llm_unavailable_error, public_llm_error

LOCALES = Path(__file__).resolve().parents[1] / "locales"


def test_public_llm_error_strips_gemini_quota_json():
    raw = (
        "Impossible de générer les documents : Aucun moteur IA disponible "
        "groq : Réponse Groq vide. gemini : Connexion Gemini impossible "
        "(clé AQ.). gemini-3-flash-preview/SDK: 429 RESOURCE_EXHAUSTED "
        "{'error': {'code': 429, 'message': 'You exceeded your current quota'}}"
    )
    message = public_llm_error(raw)
    assert "Limite IA" in message
    assert "{" not in message
    assert "RESOURCE_EXHAUSTED" not in message


@pytest.mark.parametrize(
    "raw",
    [
        "groq : GROQ_API_KEY absente des secrets.",
        "Aucune clé IA utilisable. Ajoutez GROQ_API_KEY, GEMINI_API_KEY ou OPENAI_API_KEY.",
        "La clé du fichier `.env` est invalide. Recréez une clé sur console.groq.com/keys.",
        "gemini: 503 upstream error",
        "",
    ],
)
def test_the_candidate_never_reads_the_technical_text(raw):
    assert public_llm_error(raw) == t("api.ai_unavailable")
    assert public_llm_error(raw, "api.technical_problem") == t("api.technical_problem")


def test_no_text_for_people_names_a_key_of_the_server():
    for file in ("fr", "en", "de", "es", "it", "pt"):
        texts = json.loads((LOCALES / f"{file}.json").read_text(encoding="utf-8"))
        shown = {key: text for key, text in texts.items() if key.startswith(("api.", "analysis.progress.")) or key == "job.apply_auto_mail_not_configured"}
        assert [key for key, text in shown.items() if re.search(r"_API_KEY|\.env|SMTP", text)] == []


def test_is_llm_unavailable_detects_quota_and_empty():
    assert is_llm_unavailable_error("429 RESOURCE_EXHAUSTED")
    assert is_llm_unavailable_error("Réponse Groq vide.")
    assert is_llm_unavailable_error("Aucun moteur IA disponible")
    assert not is_llm_unavailable_error("JSON invalide dans la réponse")
