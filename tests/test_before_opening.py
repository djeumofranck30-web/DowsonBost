"""What a server left alone must survive: failing searches, form floods, failed backups."""

from __future__ import annotations

import os
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from auth import authenticate_user, init_db, register_user
from constants import PUBLIC_FORM_MAX_PER_IP
from persistence import get_users_due_for_auto_search, save_notification_settings, upsert_active_cv_document
from services.analysis_worker import process_next_analysis_job
from services import incident_alerts

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def user_id(sqlite_db) -> int:
    init_db()
    ok, message = register_user(
        "Jane Doe",
        "jane@example.com",
        "Secret123!",
        target_job_title="Developer",
        selected_countries=["France"],
        admin_regions=["Île-de-France"],
        selected_departments=[{"code": "75", "name": "Paris", "region": "Île-de-France"}],
        selected_cities=["Paris"],
    )
    assert ok, message
    return int(authenticate_user("jane@example.com", "Secret123!")[2]["id"])


@pytest.mark.parametrize("weekday", ["daily", "monday"])
def test_failed_search_is_not_repeated_at_each_check(user_id, monkeypatch, weekday):
    import database
    from scripts import run_scheduled_search

    calls = []

    def _fail(*_args, **_kwargs):
        calls.append(1)
        raise RuntimeError("AI down")

    save_notification_settings(user_id, {"auto_search_enabled": True, "auto_search_weekday": weekday})
    with database.connect() as conn:
        conn.execute("UPDATE user_notification_settings SET next_auto_search_at = '2020-01-01T00:00:00+00:00'")
    upsert_active_cv_document(user_id, "f", "CV", {})
    monkeypatch.setattr("services.pipeline.run_cv_analysis_pipeline", _fail)
    monkeypatch.setattr(database, "configure_database", lambda *_args, **_kwargs: None)

    for _ in range(2):
        run_scheduled_search.main()
        while process_next_analysis_job():
            pass

    assert len(calls) == 1
    assert get_users_due_for_auto_search() == []
    with database.connect() as conn:
        after = conn.execute("SELECT next_auto_search_at AS at FROM user_notification_settings").fetchone()["at"]
    assert datetime.fromisoformat(after) <= datetime.now(timezone.utc) + timedelta(days=1)


def test_public_forms_are_limited_per_visitor(sqlite_db):
    from api.main import app

    client = TestClient(app)
    body = {"email": "nobody@example.com"}
    codes = [client.post("/auth/password-reset/request", json=body).status_code for _ in range(PUBLIC_FORM_MAX_PER_IP)]
    assert 429 not in codes
    for path, form in (
        ("/auth/password-reset/request", body),
        ("/auth/password-reset/code", {**body, "full_name": "No Body"}),
        ("/auth/register", {**body, "full_name": "No Body", "password": "Secret123!"}),
    ):
        assert client.post(path, json=form).status_code == 429


def test_backup_problem_is_reported_once_a_day(sqlite_db, tmp_path, monkeypatch):
    init_db()
    assert not incident_alerts.record_backup_incident()  # no folder configured
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    assert not incident_alerts.record_backup_incident()  # new server, first copy not made yet

    copy = tmp_path / "dowsonbost-2026-01-01_0000.sql.gz"
    copy.touch()
    assert not incident_alerts.record_backup_incident()
    old = time.time() - 48 * 3600
    os.utime(copy, (old, old))
    assert incident_alerts.record_backup_incident()
    assert not incident_alerts.record_backup_incident()

    sent = []
    monkeypatch.setattr(incident_alerts, "email_configured", lambda: True)
    monkeypatch.setattr(incident_alerts, "get_admin_accounts", lambda: [("admin@example.com", "x")])
    monkeypatch.setattr(
        incident_alerts, "send_alert_email", lambda _to, subject, body, **_k: (sent.append((subject, body)) or True, "")
    )
    assert incident_alerts.run_due_incident_alerts() == "sent"
    assert "Sauvegarde" in sent[0][0] and "36 heures" in sent[0][1]


def test_failed_backup_leaves_a_mark(sqlite_db, tmp_path, monkeypatch):
    init_db()
    (tmp_path / "ECHEC").touch()
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    assert incident_alerts.record_backup_incident()


@pytest.mark.parametrize("script", ["migrate_from_supabase.sh", "migrate_to_neon.sh"])
def test_copy_scripts_read_the_example_settings(script, tmp_path):
    """The values of .env hold spaces, < > and &: the shell must not run them."""
    source = (ROOT / "deploy" / script).read_text(encoding="utf-8")
    function = source[source.index("env_value() {"):source.index("\n}\n") + 3]
    (tmp_path / ".env").write_text(
        "SMTP_FROM=DowsonBost <a@example.com>\nPOSTGRES_USER=jane\n"
        "DATABASE_URL='postgresql://u:p@host/db?sslmode=require&channel_binding=require'\n",
        encoding="utf-8",
    )
    command = f'set -eu\n{function}\nenv_value POSTGRES_USER; env_value DATABASE_URL; env_value MISSING'
    answer = subprocess.run(["sh", "-c", command], cwd=tmp_path, capture_output=True, text=True, check=True)
    assert answer.stdout.split() == ["jane", "postgresql://u:p@host/db?sslmode=require&channel_binding=require"]
