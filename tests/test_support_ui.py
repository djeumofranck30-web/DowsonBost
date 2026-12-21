"""Support chat is wired into candidate nav, locales, and admin inbox."""

from __future__ import annotations

import json
from pathlib import Path

from constants import NAV_PAGE_KEYS
from ui.theme import THEME
from app_source import app_source

ROOT = Path(__file__).resolve().parents[1]


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_support_is_in_candidate_navigation():
    assert "support" in NAV_PAGE_KEYS
    app = app_source()
    assert "def render_support_page" in app
    assert "start_user_support_conversation" in app
    assert 'key="support_new"' in app
    assert 'if page == "support":' in app
    assert "def render_floating_chat_fab" in app
    assert "render_floating_chat_fab(" in app
    theme = _read("ui/theme.py")
    assert '"support": "💬"' in theme
    assert ".support-thread" in theme
    assert ".support-bubble.user" in theme
    assert "@keyframes db-chat-pulse" in theme
    assert "#db-chat-fab" in theme
    assert "pointer-events: auto" in theme
    assert 'st.query_params.get("nav")' in app
    assert THEME["primary"] in app
    fab_fn = app.split("def render_floating_chat_fab")[1].split("def render_history_page")[0]
    assert 'createElement("button")' in fab_fn
    assert "st-key-main_navigation" in fab_fn
    assert "Messagerie" in fab_fn
    assert "Inbox" in fab_fn
    assert "#E11D48" not in fab_fn
    assert ".remove()" not in fab_fn
    assert "display = \"none\"" in fab_fn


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
    dash = _read("pages/dashboard.py")
    assert "def _render_admin_support" in dash
    assert "admin_support_conversations" in dash
    assert "send_admin_support_reply" in dash
    assert "start_admin_support_conversation" in dash
    assert "admin_support_send" in dash
    assert 'key="admin_support_new"' in dash
    assert "Espace de" in dash
    assert "Espaces chat" in dash
    html = _read("admin/static/index.html")
    assert 'data-tab="support"' in html
    assert "tab-support" in html
    assert "/api/admin/support/conversations" in html
    assert "/api/admin/support/users/" in html
    assert "createNewSupportConversation" in html
    assert "support-new-btn" in html
    assert "Espace de" in html
