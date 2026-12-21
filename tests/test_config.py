"""Config helper tests."""

from __future__ import annotations


from config import get_secret, load_env_file, normalize_secret


def test_normalize_secret_strips_quotes():
    assert normalize_secret('" abc "') == "abc"


def test_get_secret_prefers_env(monkeypatch):
    monkeypatch.setenv("TEST_SECRET_KEY", "from-env")
    assert get_secret("TEST_SECRET_KEY") == "from-env"


def test_single_admin_email_and_password(monkeypatch):
    monkeypatch.setenv("ADMIN_EMAIL", "boss@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", "SecretAdmin!")
    monkeypatch.delenv("ADMIN_EMAILS", raising=False)
    monkeypatch.delenv("ADMIN_PASSWORDS", raising=False)
    monkeypatch.delenv("ADMIN_ACCOUNTS", raising=False)
    from config import get_admin_accounts

    assert get_admin_accounts() == [("boss@example.com", "SecretAdmin!")]


def test_load_env_file_keeps_existing_environment(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\n"
        "DOWSON_TEST_A=from-file\n"
        'export DOWSON_TEST_B="quoted value"\n'
        "DOWSON_TEST_C=from-file\n"
        "not a line\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("DOWSON_TEST_A", raising=False)
    monkeypatch.delenv("DOWSON_TEST_B", raising=False)
    monkeypatch.setenv("DOWSON_TEST_C", "from-env")
    assert load_env_file(env_file) == 2
    assert get_secret("DOWSON_TEST_A") == "from-file"
    assert get_secret("DOWSON_TEST_B") == "quoted value"
    assert get_secret("DOWSON_TEST_C") == "from-env"


def test_load_env_file_missing_is_noop(tmp_path):
    assert load_env_file(tmp_path / "absent.env") == 0
