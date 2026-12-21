"""Support chat locales and admin inbox."""

from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_support_locale_keys_exist():
    for locale in ("fr", "en"):
        data = json.loads(_read(f"locales/{locale}.json"))
        for key in (
            "nav.support",
            "hero.support.title",
            "hero.support.subtitle",
            "support.hint",
            "support.send",
            "support.empty",
            "support.empty_list",
            "support.empty_pane",
            "support.conversations",
            "support.new",
            "support.new_title",
            "support.fab_label",
            "support.fab_help",
        ):
            assert key in data, f"missing {key} in {locale}.json"
            assert str(data[key]).strip()
    fr = json.loads(_read("locales/fr.json"))
    assert fr["hero.support.title"] == "Messagerie"
    assert "Nouveau" in fr["support.new"]
    assert "Nouvelle conversation" in fr["support.new_title"]


def test_admin_dashboard_has_per_user_inbox():
    html = _read("admin/static/index.html")
    assert 'data-tab="support"' in html
    assert "tab-support" in html
    assert "/api/admin/support/conversations" in html
    assert "/api/admin/support/users/" in html
    assert "createNewSupportConversation" in html
    assert "support-new-btn" in html
    assert "Espace de" in html
