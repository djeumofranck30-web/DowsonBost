"""Login page uses a stacked 2026 form layout inside the card."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_auth_footer_locale_keys_exist():
    for locale in ("fr", "en"):
        data = json.loads((ROOT / f"locales/{locale}.json").read_text(encoding="utf-8"))
        assert data["auth.footer.no_account"]
        assert data["auth.footer.create"]
        assert data["auth.login.submit"]
        assert data["auth.login.forgot"]
        assert "majuscules" in data["auth.register.wizard.identity_hint"].lower() or "capitals" in data["auth.register.wizard.identity_hint"].lower()
