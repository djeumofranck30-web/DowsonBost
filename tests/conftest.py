"""Pytest configuration."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Force SQLite in-memory style tests via temp file
os.environ.setdefault("DATABASE_URL", "")
# Offers collected in advance: only the tests about them read them.
os.environ["OFFER_STORE_ENABLED"] = "0"
# Off by default (minors): many tests use it as a second provider.
os.environ["GEMINI_ALLOWED"] = "1"


@pytest.fixture(autouse=True)
def _reset_serpapi_quota_breaker():
    """Keep the SerpAPI circuit breaker from leaking between tests."""
    from job_providers import clear_board_cache, reset_serpapi_quota_state

    clear_board_cache()
    reset_serpapi_quota_state()
    yield
    reset_serpapi_quota_state()


@pytest.fixture(autouse=True)
def _reset_request_state():
    """Refused logins and the current language must not leak between tests."""
    from api.throttle import reset_login_attempts
    from i18n import _current_locale
    from services import ai_services, analysis_sizes, career_sites, features, service_keys
    from services.ai_turns import forget_turns
    from services.candidate_index import clear_candidate_index
    from services.company_offers import clear_read_offers
    from services.llm_usage import bind_usage_user_id
    from services.shared_reads import clear_shared_lists

    _current_locale.set(None)
    clear_candidate_index()
    clear_read_offers()
    clear_shared_lists()
    career_sites.forget()
    features.forget()
    analysis_sizes.forget()
    ai_services.forget()
    service_keys.forget()
    forget_turns()
    bind_usage_user_id(None)

    reset_login_attempts()


@pytest.fixture(autouse=True)
def _adults(request, monkeypatch):
    """The accounts of the other tests have no date of birth: they use the AI as adults."""
    if request.module.__name__.rpartition(".")[2] != "test_minors":
        monkeypatch.setattr("services.minors.WITHOUT_DATE", "open")


@pytest.fixture()
def sqlite_db(tmp_path, monkeypatch):
    """Configure isolated SQLite database for a test."""
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", "")
    from database import SQLITE_PATH

    monkeypatch.setattr("database.SQLITE_PATH", db_path)
    monkeypatch.setattr("database._configured", False)
    monkeypatch.setattr("database._config_key", None)
    monkeypatch.setattr("database._backend", "sqlite")
    from auth import _db_initialized_for
    import auth

    auth._db_initialized_for = None
    from database import configure_database

    configure_database("", password="")
    try:
        import services.llm_usage as llm_usage

        llm_usage._table_ready = False
    except Exception:
        pass
    import persistence

    persistence._persistence_initialized_for = None
    from auth import init_db

    init_db()
    yield db_path
