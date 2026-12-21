"""Analysis page shows a simple ranked list; dashboard keeps full ATS cards."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_simple_results_locale_keys_exist() -> None:
    for locale in ("fr", "en"):
        data = json.loads(_read(f"locales/{locale}.json"))
        for key in (
            "results.simple_summary",
            "results.simple_hint",
            "results.open_dashboard",
            "results.simple_title",
            "results.simple_score",
            "results.prepare_apply",
            "job.apply_auto_ready",
            "job.apply_auto_setup",
            "job.analyze_offer",
            "job.apply_unexpected",
        ):
            assert key in data, f"missing {key} in {locale}.json"
            assert str(data[key]).strip()
    hint = json.loads(_read("locales/fr.json"))["results.simple_hint"].lower()
    assert "tableau de bord" in hint
    assert "automatiquement" in hint
    assert "manuellement" in hint
    assert "hunter" in hint
