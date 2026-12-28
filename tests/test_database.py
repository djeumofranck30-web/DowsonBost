"""Postgres connection helpers — pooler reuse and error wrapping."""

from __future__ import annotations

import pytest

from database import (
    apply_database_pool_mode,
    is_postgres_connection_error,
    postgres_client_connect_kwargs,
    postgres_conninfo,
    uses_transaction_pooler,
)


POOLER_URL = (
    "postgresql://postgres.abc:secret@aws-0-eu-west-3.pooler.supabase.com:6543/postgres"
)
SESSION_POOLER_URL = (
    "postgresql://postgres.abc:secret@aws-0-eu-west-3.pooler.supabase.com:5432/postgres"
)
DIRECT_URL = "postgresql://postgres:secret@db.abc.supabase.co:5432/postgres"


def test_uses_transaction_pooler_on_supabase_port():
    assert uses_transaction_pooler(POOLER_URL) is True
    assert uses_transaction_pooler(DIRECT_URL) is False
    assert uses_transaction_pooler(SESSION_POOLER_URL) is False


def test_session_pool_mode_rewrites_transaction_port():
    rewritten = apply_database_pool_mode(POOLER_URL, mode="session")
    assert uses_transaction_pooler(rewritten) is False
    assert ":5432" in rewritten
    assert "pooler.supabase.com" in rewritten
    assert apply_database_pool_mode(POOLER_URL, mode="") == POOLER_URL
    assert apply_database_pool_mode(SESSION_POOLER_URL, mode="session") == SESSION_POOLER_URL


def test_sql_errors_are_not_connection_failures():
    assert is_postgres_connection_error(ValueError("column boom does not exist")) is False
    assert is_postgres_connection_error(RuntimeError("undefined table analysis_jobs")) is False


def test_transport_errors_are_connection_failures():
    assert is_postgres_connection_error(
        RuntimeError("server closed the connection unexpectedly")
    )
    try:
        import psycopg

        assert is_postgres_connection_error(
            psycopg.OperationalError("connection refused")
        )
    except ImportError:
        pytest.skip("psycopg not installed")


def test_disable_prepared_statements_sets_none_on_connection():
    from database import _disable_prepared_statements

    class FakeConn:
        prepare_threshold = 5

    conn = FakeConn()
    _disable_prepared_statements(conn)
    assert conn.prepare_threshold is None
    kwargs = postgres_client_connect_kwargs()
    # 0 would still PREPARE on the first query and break PgBouncer.
    assert kwargs["prepare_threshold"] is None
    assert kwargs["autocommit"] is False


def test_prepared_statement_conflict_is_not_a_bad_password():
    from database import _is_prepared_statement_conflict

    assert _is_prepared_statement_conflict(
        RuntimeError('prepared statement "_pg3_0" already exists')
    )
    assert not _is_prepared_statement_conflict(RuntimeError("syntax error"))


def test_conninfo_includes_keepalives():
    info = postgres_conninfo(POOLER_URL)
    assert "keepalives" in info
    assert "6543" in info
    assert "secret" in info


def test_query_errors_are_not_relabeled_as_connection_failures(monkeypatch):
    import database

    class FakeConn:
        closed = False

        def commit(self):
            return None

        def rollback(self):
            return None

        def close(self):
            self.closed = True

    fake = FakeConn()

    def _acquire(_row_factory):
        database._pg_local.conn = fake
        return fake

    monkeypatch.setattr(database, "_configured", True)
    monkeypatch.setattr(database, "_backend", "postgres")
    monkeypatch.setattr(database, "_database_url", POOLER_URL)
    monkeypatch.setattr(database, "_acquire_postgres_connection", _acquire)

    with pytest.raises(ValueError, match="undefined_column"):
        with database.connect():
            raise ValueError("undefined_column")
    assert fake.closed is True


def test_query_operational_errors_are_not_relabeled(monkeypatch):
    import database
    import psycopg

    class FakeConn:
        closed = False

        def commit(self):
            return None

        def rollback(self):
            return None

        def close(self):
            self.closed = True

    fake = FakeConn()

    def _acquire(_row_factory):
        database._pg_local.conn = fake
        return fake

    monkeypatch.setattr(database, "_configured", True)
    monkeypatch.setattr(database, "_backend", "postgres")
    monkeypatch.setattr(database, "_database_url", POOLER_URL)
    monkeypatch.setattr(database, "_acquire_postgres_connection", _acquire)

    with pytest.raises(psycopg.OperationalError, match="server closed"):
        with database.connect():
            raise psycopg.OperationalError("server closed the connection unexpectedly")
    assert fake.closed is True


def test_connect_open_failures_include_driver_message(monkeypatch):
    import database
    import psycopg

    monkeypatch.setattr(database, "_configured", True)
    monkeypatch.setattr(database, "_backend", "postgres")
    monkeypatch.setattr(database, "_database_url", POOLER_URL)

    def _acquire(_row_factory):
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr(database, "_acquire_postgres_connection", _acquire)

    with pytest.raises(RuntimeError, match="connection refused") as err:
        with database.connect():
            raise AssertionError("must not yield")
    assert "Connexion PostgreSQL impossible" in str(err.value)


def test_nested_pooler_connect_does_not_close_outer_connection(monkeypatch):
    import database

    class FakeConn:
        def __init__(self) -> None:
            self.closed = False
            self.commits = 0

        def commit(self) -> None:
            if self.closed:
                raise RuntimeError("the connection is closed")
            self.commits += 1

        def rollback(self) -> None:
            return None

        def close(self) -> None:
            self.closed = True

    fake = FakeConn()
    acquires = {"n": 0}

    def _acquire(_row_factory):
        acquires["n"] += 1
        database._pg_local.conn = fake
        return fake

    monkeypatch.setattr(database, "_configured", True)
    monkeypatch.setattr(database, "_backend", "postgres")
    monkeypatch.setattr(database, "_database_url", POOLER_URL)
    monkeypatch.setattr(database, "_acquire_postgres_connection", _acquire)
    database._pg_local.depth = 0
    database._pg_local.conn = None

    with database.connect() as outer:
        with database.connect() as inner:
            assert inner is outer
            assert fake.closed is False
        assert fake.closed is False
        assert fake.commits == 0
    assert fake.closed is True
    assert fake.commits == 1
    assert acquires["n"] == 1


def test_format_database_exception_includes_cause():
    from database import format_database_exception

    try:
        raise RuntimeError("outer") from ValueError("inner boom")
    except RuntimeError as exc:
        text = format_database_exception(exc)
    assert "outer" in text
    assert "inner boom" in text


def test_configure_database_skips_identical_rerun():
    import database

    database._configured = False
    database._config_key = None
    assert database.configure_database("", password="") == "sqlite"
    first_key = database._config_key
    assert database.configure_database("", password="") == "sqlite"
    assert database._config_key == first_key
    assert database._configured is True


def test_configure_database_session_mode_uses_port_5432(monkeypatch):
    import database
    from urllib.parse import urlparse

    monkeypatch.setenv("DATABASE_POOL_MODE", "session")
    database._configured = False
    database._config_key = None
    try:
        assert database.configure_database(POOLER_URL) == "postgres"
        parsed = urlparse(database._database_url)
        assert parsed.port == 5432
        assert parsed.hostname == "aws-0-eu-west-3.pooler.supabase.com"
    finally:
        database._configured = False
        database._config_key = None
        database._backend = "sqlite"
        database._database_url = ""
        database._database_password = ""


def test_session_pooler_keeps_connection_open(monkeypatch):
    import database

    class FakeConn:
        def __init__(self) -> None:
            self.closed = False
            self.commits = 0

        def commit(self) -> None:
            self.commits += 1

        def rollback(self) -> None:
            return None

        def close(self) -> None:
            self.closed = True

    fake = FakeConn()

    def _acquire(_row_factory):
        database._pg_local.conn = fake
        return fake

    monkeypatch.setattr(database, "_configured", True)
    monkeypatch.setattr(database, "_backend", "postgres")
    monkeypatch.setattr(database, "_database_url", SESSION_POOLER_URL)
    monkeypatch.setattr(database, "_acquire_postgres_connection", _acquire)
    database._pg_local.depth = 0
    database._pg_local.conn = None

    with database.connect():
        pass
    assert fake.closed is False
    assert fake.commits == 1


def test_self_hosted_postgres_sslmode_from_env(monkeypatch):
    from database import normalize_database_url, postgres_connect_kwargs

    monkeypatch.setenv("DATABASE_SSLMODE", "disable")
    url = normalize_database_url("postgresql://dowsonbost@db:5432/dowsonbost", "secret")
    assert "sslmode=disable" in url
    assert postgres_connect_kwargs(url)["sslmode"] == "disable"


def test_postgres_sslmode_defaults_to_prefer(monkeypatch):
    from database import normalize_database_url, postgres_connect_kwargs

    monkeypatch.delenv("DATABASE_SSLMODE", raising=False)
    url = normalize_database_url("postgresql://dowsonbost@db:5432/dowsonbost", "secret")
    assert postgres_connect_kwargs(url)["sslmode"] == "prefer"


def test_transaction_pool_mode_closes_connections_on_any_port(monkeypatch):
    neon = "postgresql://u:p@ep-quiet-1234.eu-central-1.aws.neon.tech/neondb?sslmode=require"
    monkeypatch.delenv("DATABASE_POOL_MODE", raising=False)
    assert uses_transaction_pooler(neon) is False
    monkeypatch.setenv("DATABASE_POOL_MODE", "transaction")
    assert uses_transaction_pooler(neon) is True


def test_neon_url_keeps_ssl_and_drops_unknown_options():
    from database import normalize_database_url

    url = normalize_database_url(
        "postgresql://u:p@ep-quiet-1234-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    )
    assert url.endswith("/neondb?sslmode=require")


def test_pool_mode_shares_connections_then_closes_idle_ones(monkeypatch):
    import socket
    import threading
    import time

    import database

    class FakeConn:
        def __init__(self) -> None:
            self.closed = False
            self.local, self.server = socket.socketpair()

        def fileno(self) -> int:
            return self.local.fileno()

        def commit(self) -> None:
            return None

        def rollback(self) -> None:
            return None

        def close(self) -> None:
            self.closed = True
            self.local.close()

    opened: list[FakeConn] = []

    def fake_connect(*_args, **_kwargs):
        opened.append(FakeConn())
        return opened[-1]

    monkeypatch.setenv("DATABASE_POOL_MODE", "pool")
    monkeypatch.setattr("psycopg.connect", fake_connect)
    monkeypatch.setattr(database, "_configured", True)
    monkeypatch.setattr(database, "_backend", "postgres")
    monkeypatch.setattr(database, "_database_url", DIRECT_URL)
    monkeypatch.setattr(database, "_pool_idle", [])
    database._pg_local.depth = 0
    database._pg_local.conn = None

    def use_once() -> None:
        with database.connect():
            pass

    # Another thread reuses the connection released by this one.
    use_once()
    thread = threading.Thread(target=use_once)
    thread.start()
    thread.join()
    assert len(opened) == 1

    # The connection of a failed transaction is not reused.
    with pytest.raises(ValueError):
        with database.connect():
            raise ValueError("boom")
    assert opened[0].closed is True
    use_once()
    assert len(opened) == 2

    # The server closed it while idle (Neon went to sleep): open a new one.
    opened[1].server.close()
    use_once()
    assert len(opened) == 3
    assert opened[1].closed is True

    # Idle connections do not stay open.
    monkeypatch.setattr(database, "_POOL_IDLE_SECONDS", 0.05)
    monkeypatch.setattr(database, "_pool_reaper", None)
    database._close_idle_pool()
    use_once()
    deadline = time.monotonic() + 5
    while not opened[-1].closed and time.monotonic() < deadline:
        time.sleep(0.02)
    assert opened[-1].closed is True


def test_shared_connections_are_limited_in_each_process(monkeypatch):
    """PostgreSQL refuses everyone past its limit: the threads in excess wait for their turn."""
    import threading
    import time
    from types import SimpleNamespace

    import database

    monkeypatch.setattr(database, "database_backend", lambda: "postgres")
    monkeypatch.setattr(database, "ensure_configured", lambda: None)
    monkeypatch.setattr(database, "uses_connection_pool", lambda: True)
    monkeypatch.setattr(database, "uses_transaction_pooler", lambda _url="": False)
    monkeypatch.setattr(database, "_release_pooled_connection", lambda: None)
    monkeypatch.setattr(database, "_pool_turns", threading.BoundedSemaphore(3))
    monkeypatch.setattr(
        database, "_acquire_postgres_connection",
        lambda _factory: SimpleNamespace(commit=lambda: None, rollback=lambda: None, close=lambda: None),
    )
    lock, working, most = threading.Lock(), [0], [0]

    def work(fails: bool) -> None:
        try:
            with database.connect():
                with lock:
                    working[0] += 1
                    most[0] = max(most[0], working[0])
                time.sleep(0.02)
                with lock:
                    working[0] -= 1
                if fails:
                    raise ValueError
        except ValueError:
            pass

    threads = [threading.Thread(target=work, args=(number % 2 == 0,)) for number in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most[0] == 3
    assert all(database._pool_turns.acquire(blocking=False) for _ in range(3))


def test_no_query_holds_a_percent_sign_that_postgres_would_read_as_a_value():
    """SQLite accepts ``LIKE '%,'``; psycopg takes the sign for a placeholder and refuses the query."""
    import re
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    found = [
        f"{path.relative_to(root)}: {line.strip()}"
        for folder in ("services", "api")
        for path in (root / folder).rglob("*.py")
        for line in path.read_text(encoding="utf-8").splitlines()
        if re.search(r"\b(I?LIKE|LOWER|REPLACE)\b.*'[^']*%", line)
    ]
    assert found == []
