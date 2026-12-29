"""Honest apply UX: 3-step register, no job-board password, depth caps."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_open_site_locale_keys() -> None:
    fr = json.loads(_read("locales/fr.json"))
    en = json.loads(_read("locales/en.json"))
    assert "{name}" in fr["accounts.open_site"]
    assert "ouvrir" in fr["accounts.open_site"].lower()
    assert "{name}" in en["accounts.open_site"]
    assert "open" in en["accounts.open_site"].lower()
    assert "dépliez" in fr["accounts.hint"].lower()


def test_every_connectable_site_has_https_access_url() -> None:
    from job_providers import CONNECTABLE_JOB_PROVIDERS, job_board_access_url

    for provider in CONNECTABLE_JOB_PROVIDERS:
        url = job_board_access_url(provider)
        assert url, provider
        assert url.startswith("https://"), provider


def test_depth_labels_are_caps_not_guarantees() -> None:
    fr = json.loads(_read("locales/fr.json"))
    en = json.loads(_read("locales/en.json"))
    assert "jusqu'à {offers}" in fr["depth.rapide"]
    assert "jusqu'à {offers}" in fr["depth.standard"]
    assert "jusqu'à {offers}" in fr["depth.etendu"]
    assert "up to {offers}" in en["depth.rapide"]
    assert "up to {offers}" in en["depth.etendu"]
    assert "plafond" in fr["app.analysis_depth_help"].lower()
