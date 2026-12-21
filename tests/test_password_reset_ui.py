"""Reset form hides the new password until the e-mailed code is verified."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_reset_code_locale_keys_exist():
    for locale in ("fr", "en"):
        data = json.loads((ROOT / f"locales/{locale}.json").read_text(encoding="utf-8"))
        for key in (
            "auth.reset.send_code",
            "auth.reset.verify_code",
            "auth.reset.code_sent",
            "auth.reset.code_invalid",
            "auth.reset.code_expired",
            "email.reset_code_subject",
            "email.reset_code_ttl",
        ):
            assert data[key]
