"""Compact button styling is applied globally."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_admin_html_buttons_follow_saas_cta():
    html = (ROOT / "admin/static/index.html").read_text(encoding="utf-8")
    assert "padding: 14px 22px" in html
    assert "min-height: 48px" in html
    assert "border-radius: 8px" in html


def test_dashboard_insight_locale_keys_exist():
    import json

    for locale in ("fr", "en"):
        data = json.loads((ROOT / f"locales/{locale}.json").read_text(encoding="utf-8"))
        for key in (
            "dashboard.insights_title",
            "dashboard.chart_status",
            "dashboard.chart_scores",
            "dashboard.chart_count",
            "dashboard.quality_title",
            "dashboard.top_matches",
            "dashboard.band_high",
        ):
            assert key in data, key
