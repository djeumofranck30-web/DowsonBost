"""What the check from outside sees, and the issue it opens."""

from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from api.main import app
from auth import init_db
from database import connect
from services import site_health

ROOT = Path(__file__).resolve().parents[1]


def _ago(**delta) -> str:
    return (datetime.now(timezone.utc) - timedelta(**delta)).replace(microsecond=0).isoformat()


@pytest.fixture()
def look(sqlite_db, monkeypatch):
    init_db()

    def _look():
        monkeypatch.setattr(site_health, "_last", None)
        response = TestClient(app).get("/health/full")
        return response.status_code, response.json()["problems"]

    return _look


def _job(status: str, created: str, started: str | None = None) -> None:
    with connect() as conn:
        conn.execute("INSERT OR IGNORE INTO users (id, email, password_hash, full_name, created_at) VALUES (1, 'a@example.com', 'x', 'A', ?)", (created,))
        conn.execute(
            "INSERT INTO analysis_jobs (user_id, status, created_at, started_at, job_provider, matching_pool,"
            " matching_top, user_profile_json) VALUES (1, ?, ?, ?, 'adzuna', 1, 1, '{}')",
            (status, created, started),
        )


def test_new_site_is_healthy(look):
    assert look() == (200, [])


def test_waiting_analyses_are_a_problem_only_when_nothing_moves(look):
    _job("queued", _ago(minutes=5))
    assert look() == (200, [])
    _job("queued", _ago(hours=1))
    assert look() == (503, ["analyses"])
    _job("running", _ago(hours=1), _ago(minutes=2))
    assert look() == (200, [])


def test_stopped_tasks_and_failed_backups_are_seen(look, tmp_path, monkeypatch):
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    site_health.record_tasks_done()
    assert look() == (200, [])
    for mark in ("ECHEC", "ECHEC_RESTAURATION", "ECHEC_COPIE"):
        (tmp_path / mark).touch()
        site_health.record_tasks_done()
        assert look() == (503, ["backups"])
        (tmp_path / mark).unlink()
    site_health.record_tasks_done()
    monkeypatch.setattr(site_health, "TASKS_MAX_AGE_HOURS", 0)
    assert look() == (503, ["planned_tasks"])


def test_database_down_says_nothing_more(look, monkeypatch):
    def _refused():
        raise RuntimeError("host db.example refused")

    monkeypatch.setattr(site_health, "connect", _refused)
    assert look() == (503, ["database"])


FAKE_CURL = """#!/bin/sh
for word; do last="$word"; done
case "$last" in
  */api/health/full) [ -z "$PROBLEMS" ] && printf '{"problems":[]}' > health.json && printf 200 && exit
    printf '{"problems":["%s"]}' "$PROBLEMS" > health.json; printf 503 ;;
  *) printf "$HOME_CODE" ;;
esac
"""
FAKE_GH = """#!/bin/sh
case "$*" in *"-X GET"*) printf '%s' "$OPEN" ;; *) echo "$*" >> calls.txt ;; esac
"""


@pytest.mark.skipif(not shutil.which("jq"), reason="jq is needed")
@pytest.mark.parametrize(
    ("home", "problems", "already_open", "expected"),
    [
        ("200", "", "", []),
        ("502", "", "", ["title=Le site ne répond plus", "réponse 502"]),
        ("200", "planned_tasks", "", ["title=Le site ne répond plus", "tâches planifiées"]),
        ("502", "", "7", []),
        ("200", "", "7", ["issues/7/comments", "issues/7 --silent -f state=closed"]),
    ],
)
def test_one_issue_per_outage(tmp_path, home, problems, already_open, expected):
    workflow = yaml.safe_load((ROOT / ".github/workflows/watch-site.yml").read_text(encoding="utf-8"))
    script = workflow["jobs"]["watch"]["steps"][0]["run"]
    for name, content in (("curl", FAKE_CURL), ("gh", FAKE_GH)):
        (tmp_path / name).write_text(content, encoding="utf-8")
        (tmp_path / name).chmod(0o755)
    env = {
        "PATH": f"{tmp_path}:{os.environ['PATH']}", "SITE_URL": "http://site.example/", "REPO": "o/r", "OWNER": "o",
        "PAUSE": "0", "HOME_CODE": home, "PROBLEMS": problems, "OPEN": already_open,
    }
    subprocess.run(["bash", "-e", "-c", script], cwd=tmp_path, env=env, check=True, timeout=30)
    calls = tmp_path / "calls.txt"
    text = calls.read_text(encoding="utf-8") if calls.exists() else ""
    assert bool(text) == bool(expected)
    for part in expected:
        assert part in text
