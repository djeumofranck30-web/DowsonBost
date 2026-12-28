"""The API runs in several processes: what they must share, and the threads kept for the slow routes."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api import slow_routes, throttle
from api.throttle import LoginAttempt

ROOT = Path(__file__).resolve().parents[1]
_ATTEMPTS = """
from types import SimpleNamespace
from fastapi import HTTPException
from api.throttle import LoginAttempt
visitor = SimpleNamespace(client=SimpleNamespace(host="8.8.8.8"), headers={})
accepted = 0
for _ in range(4):
    try:
        LoginAttempt(visitor, "jane@example.com")
        accepted += 1
    except HTTPException:
        pass
print(accepted)
"""


def _python(code: str, **variables: str) -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-c", code], cwd=ROOT, env={**os.environ, **variables}, stdout=subprocess.PIPE, text=True
    )


def test_refused_logins_are_counted_by_all_the_processes_together(tmp_path):
    processes = [_python(_ATTEMPTS, API_LIMITS_FILE=str(tmp_path / "limits.db")) for _ in range(3)]
    assert sum(int(process.communicate()[0]) for process in processes) == 5


def test_processes_sign_with_the_same_temporary_key(monkeypatch):
    import config

    for name in ("JWT_SECRET", "SECRET_KEY"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv(config._SHARED_JWT_SECRET, "")
    monkeypatch.setattr(config, "get_secret", lambda _name, default="": default)
    monkeypatch.setattr(config, "_ephemeral_jwt_secret", "")
    config.share_temporary_jwt_secret()
    key = config.get_jwt_secret()
    monkeypatch.setattr(config, "_ephemeral_jwt_secret", "")  # another process
    assert config.get_jwt_secret() == key
    assert not config.jwt_secret_is_permanent()


def test_routes_waiting_for_the_ai_do_not_stop_the_others(monkeypatch):
    app, answer, waiting = FastAPI(), threading.Event(), threading.Semaphore(0)

    @app.get("/slow")
    @slow_routes.waits
    def slow() -> str:
        waiting.release()
        answer.wait(20)
        return "slow"

    @app.get("/page")
    def page() -> str:
        return "page"

    with TestClient(app) as client:
        requests = [threading.Thread(target=client.get, args=("/slow",)) for _ in range(45)]
        for request in requests:
            request.start()
        try:
            for _ in requests:  # more than the 40 threads of the ordinary routes
                assert waiting.acquire(timeout=10)
            assert client.get("/page").json() == "page"
        finally:
            answer.set()
        for request in requests:
            request.join()


class _Postgres:
    """What the throttle asks of PostgreSQL, answered by SQLite."""

    def __init__(self) -> None:
        self.db = sqlite3.connect(":memory:")

    def execute(self, sql, values=()):
        if "advisory" in sql:
            return None
        return SimpleNamespace(fetchone=self.db.execute(sql.replace("UNLOGGED ", "").replace("%s", "?"), values).fetchone)


def test_several_machines_count_in_the_database_without_any_address(monkeypatch):
    base = _Postgres()

    @contextmanager
    def connect():
        with base.db:
            yield base

    monkeypatch.setenv(throttle.LIMITS_SHARED_VARIABLE, "1")
    monkeypatch.setattr(throttle, "database_backend", lambda: "postgres")
    monkeypatch.setattr(throttle, "connect", connect)
    visitor = SimpleNamespace(client=SimpleNamespace(host="8.8.8.8"), headers={})
    refused = 0
    for _ in range(8):
        monkeypatch.setattr(throttle, "_shared_table_ready", False)  # as many machines
        try:
            LoginAttempt(visitor, "jane@example.com")
        except HTTPException:
            refused += 1
    assert refused == 3
    kept = str(base.db.execute("SELECT * FROM api_limits").fetchall())
    assert "8.8.8.8" not in kept and "jane" not in kept
    LoginAttempt(visitor, "paul@example.com").accepted()
    assert base.db.execute("SELECT COUNT(*) FROM api_limits WHERE kind = 'place'").fetchone()[0] == 1


def test_one_machine_never_writes_its_limits_in_the_database(monkeypatch):
    monkeypatch.setattr(throttle, "database_backend", lambda: "postgres")
    assert not throttle._shared()
