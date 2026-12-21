"""Candidate dashboard and profile layout."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def test_dashboard_and_profile_locale_keys_exist():
    for locale in ("fr", "en"):
        data = json.loads(_read(f"locales/{locale}.json"))
        for key in (
            "dashboard.empty_title",
            "dashboard.empty_text",
            "dashboard.empty_cta",
            "dashboard.filters_title",
            "dashboard.quality_title",
            "overview.shortcuts_title",
            "overview.go_diagnostic",
            "nav.events",
            "hero.events.title",
            "workspace.context_title",
            "dashboard.metric_avg_score",
            "dashboard.top_matches",
            "profile.tab_search",
            "profile.tab_accounts",
            "profile.tab_alerts",
            "profile.tab_security",
            "profile.geo_section",
            "profile.password_section",
            "profile.current_password",
            "profile.new_password",
            "profile.confirm_password",
            "profile.change_password",
            "profile.password_mismatch",
            "profile.freelance_mode",
            "profile.freelance_locked_help",
            "profile.search_mode",
            "profile.search_mode.emploi",
            "profile.search_mode.freelance",
            "profile.daily_rate",
            "profile.portfolio_url",
            "profile.photo.title",
            "profile.photo.upload",
            "profile.photo.remove",
            "profile.delete_kicker",
            "profile.delete_title",
            "profile.delete_button",
        ):
            assert key in data, f"missing {key} in {locale}.json"
            assert str(data[key]).strip()
