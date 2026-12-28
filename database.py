"""Database connection layer — SQLite (local) or PostgreSQL (production)."""

from __future__ import annotations

import os
import re
import select
import sqlite3
import threading
import time
from contextlib import contextmanager, suppress
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse, urlunparse

SQLITE_PATH = Path(__file__).parent / "data" / "users.db"

_backend: str = "sqlite"
_database_url: str = ""
_database_password: str = ""
_configured = False
_config_key: tuple[str, ...] | None = None
_pg_local = threading.local()
_sqlite_local = threading.local()

# DATABASE_POOL_MODE=pool: open connections shared by all threads. They are
# closed after a short idle time so a serverless database (Neon) can sleep.
# At most this many work at once in each process: the other threads wait for their turn.
# PostgreSQL refuses everyone past ``max_connections``: fewer in each process with many machines.
_POOL_MAX_CONNECTIONS = max(2, int(os.getenv("DATABASE_POOL_MAX", "").strip() or 20))
# Then go on without a turn: a thread may be waiting for another one that holds a connection.
_POOL_MAX_WAIT_SECONDS = 15.0
_pool_turns = threading.BoundedSemaphore(_POOL_MAX_CONNECTIONS)
_POOL_IDLE_SECONDS = 60.0
_pool_lock = threading.Lock()
_pool_idle: list[tuple[Any, float]] = []
_pool_reaper: threading.Thread | None = None


# Any number, as long as every process uses the same.
_SCHEMA_LOCK_ID = 7304


class DatabaseConfigError(ValueError):
    """Invalid DATABASE_URL configuration."""


def _strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1].strip()
    return value


def _clean_password(value: str) -> str:
    """Strip quotes and accidental bracket wrapping from passwords."""
    password = _strip_quotes(value)
    if len(password) >= 2 and password[0] == "[" and password[-1] == "]":
        password = password[1:-1]
    return password


def _merge_password_into_url(url: str, password: str) -> str:
    """Inject or replace password in a PostgreSQL URL."""
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.hostname:
        raise DatabaseConfigError("DATABASE_URL invalide — format attendu : postgresql://user:pass@host:port/db")

    username = parsed.username or "postgres"
    encoded_password = quote(password, safe="")
    host = parsed.hostname
    port = f":{parsed.port}" if parsed.port else ""
    netloc = f"{username}:{encoded_password}@{host}{port}"
    return urlunparse(parsed._replace(netloc=netloc))


def normalize_database_url(url: str, password_override: str = "") -> str:
    """Normalize and validate a PostgreSQL connection URL."""
    url = _strip_quotes(url)
    password_override = _clean_password(password_override)

    if not url:
        return ""

    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]

    if not url.startswith("postgresql://"):
        raise DatabaseConfigError(
            "DATABASE_URL doit commencer par postgresql:// (exemple : postgresql://dowsonbost@db:5432/dowsonbost)."
        )

    if "[YOUR-PASSWORD]" in url or "YOUR-PASSWORD" in url:
        url = url.replace("[YOUR-PASSWORD]", "")
        if ":@" in url:
            url = url.replace(":@", "@")

    parsed = urlparse(url)
    if parsed.password and ("@" in unquote(parsed.password) or "[" in parsed.password):
        raise DatabaseConfigError(
            "Le mot de passe dans DATABASE_URL contient @ ou des crochets — "
            "retirez-le de l'URL et utilisez DATABASE_PASSWORD à la place."
        )

    if password_override:
        url = _merge_password_into_url(url, password_override)
    elif not urlparse(url).password:
        # URL without password — DATABASE_PASSWORD will be merged at connect time.
        pass

    parsed = urlparse(url)
    if not parsed.hostname:
        raise DatabaseConfigError("DATABASE_URL invalide — hôte manquant.")

    if not parsed.path or parsed.path == "/":
        url = urlunparse(parsed._replace(path="/postgres"))

    parsed = urlparse(url)
    query = parse_qs(parsed.query, keep_blank_values=True)
    host = (parsed.hostname or "").lower()

    if "sslmode" not in query:
        env_sslmode = os.getenv("DATABASE_SSLMODE", "").strip().lower()
        if env_sslmode:
            query["sslmode"] = [env_sslmode]
        elif "supabase" in host or "neon" in host:
            # Legacy hosted providers (kept so a migration from them still works).
            query["sslmode"] = ["require"]

    new_query = urlencode([(k, v[0]) for k, v in query.items() if k in {"sslmode"}])
    return urlunparse(parsed._replace(query=new_query))


def database_pool_mode() -> str:
    """How PostgreSQL connections are reused.

    ``session`` keeps one per thread (database on the same server), ``pool`` shares
    them and closes the idle ones (Neon), ``transaction`` closes after each use.
    """
    return os.getenv("DATABASE_POOL_MODE", "").strip().lower()


def apply_database_pool_mode(url: str, mode: str = "") -> str:
    """Rewrite a PgBouncer transaction pooler port (6543) to session mode (5432) when asked.

    Only matters for hosted poolers; the self-hosted PostgreSQL listens on 5432.
    """
    chosen = (mode or database_pool_mode()).strip().lower()
    if chosen not in {"session", "persistent"}:
        return url
    parsed = urlparse(url)
    if int(parsed.port or 5432) != 6543:
        return url
    netloc = parsed.netloc.replace(":6543", ":5432")
    return urlunparse(parsed._replace(netloc=netloc))


def configure_database(url: str = "", password: str = "") -> str:
    """Select SQLite (default) or PostgreSQL when DATABASE_URL is set."""
    global _backend, _database_url, _database_password, _configured, _config_key
    raw_url = (url or os.getenv("DATABASE_URL", "")).strip()
    raw_password = _clean_password(password or os.getenv("DATABASE_PASSWORD", ""))
    pool_mode = database_pool_mode()
    config_key = (raw_url, raw_password, pool_mode)
    if _configured and _config_key == config_key:
        return _backend
    _close_idle_pool()

    if raw_url.startswith(("postgres://", "postgresql://")):
        _database_url = apply_database_pool_mode(normalize_database_url(raw_url, raw_password))
        _database_password = raw_password
        if not urlparse(_database_url).password and not _database_password:
            raise DatabaseConfigError(
                "Mot de passe PostgreSQL manquant. Ajoutez DATABASE_PASSWORD dans le fichier .env."
            )
        if _database_password and not urlparse(_database_url).password:
            _database_url = _merge_password_into_url(_database_url, _database_password)
        _backend = "postgres"
        _close_sqlite_connection()
    else:
        _database_url = ""
        _database_password = ""
        _backend = "sqlite"
        _close_postgres_connection()
    _configured = True
    _config_key = config_key
    return _backend


def _close_postgres_connection() -> None:
    conn = getattr(_pg_local, "conn", None)
    if conn is None:
        return
    with suppress(Exception):
        conn.close()
    _pg_local.conn = None


def _close_idle_pool(older_than: float | None = None) -> None:
    """Close pooled connections released before ``older_than`` (all when None)."""
    with _pool_lock:
        expired = [item for item in _pool_idle if older_than is None or item[1] <= older_than]
        _pool_idle[:] = [item for item in _pool_idle if item not in expired]
    for conn, _released_at in expired:
        with suppress(Exception):
            conn.close()


def _reap_idle_connections() -> None:
    global _pool_reaper
    while True:
        with _pool_lock:
            if not _pool_idle:
                _pool_reaper = None
                return
            oldest = min(released_at for _conn, released_at in _pool_idle)
        time.sleep(max(0.05, oldest + _POOL_IDLE_SECONDS - time.monotonic()))
        _close_idle_pool(time.monotonic() - _POOL_IDLE_SECONDS)


def _server_hung_up(conn: Any) -> bool:
    """True when the server closed or wrote to an idle connection (no round trip)."""
    if getattr(conn, "closed", True):
        return True
    try:
        poller = select.poll()
        poller.register(conn.fileno(), select.POLLIN)
        return bool(poller.poll(0))
    except Exception:  # noqa: BLE001
        return True


def _take_pooled_connection() -> Any | None:
    while True:
        with _pool_lock:
            if not _pool_idle:
                return None
            conn, released_at = _pool_idle.pop()
        if time.monotonic() - released_at < _POOL_IDLE_SECONDS and not _server_hung_up(conn):
            return conn
        with suppress(Exception):
            conn.close()


def _release_pooled_connection() -> None:
    """Hand this thread's connection back once its transaction is committed."""
    global _pool_reaper
    conn = getattr(_pg_local, "conn", None)
    _pg_local.conn = None
    if conn is None or getattr(conn, "closed", True):
        return
    with _pool_lock:
        if len(_pool_idle) < _POOL_MAX_CONNECTIONS:
            _pool_idle.append((conn, time.monotonic()))
            if _pool_reaper is None:
                _pool_reaper = threading.Thread(
                    target=_reap_idle_connections, name="pg-pool-reaper", daemon=True
                )
                _pool_reaper.start()
            return
    with suppress(Exception):
        conn.close()


def _close_sqlite_connection() -> None:
    conn = getattr(_sqlite_local, "conn", None)
    if conn is None:
        return
    with suppress(Exception):
        conn.close()
    _sqlite_local.conn = None
    _sqlite_local.path = None


def ensure_configured() -> None:
    if not _configured:
        configure_database(os.getenv("DATABASE_URL", ""), os.getenv("DATABASE_PASSWORD", ""))


def database_backend() -> str:
    ensure_configured()
    return _backend


def database_status() -> tuple[str, str]:
    """Return (backend_label, message) for diagnostics."""
    ensure_configured()
    if _backend == "postgres":
        host = "PostgreSQL distant"
        try:
            parsed = urlparse(_database_url)
            if parsed.hostname:
                host = parsed.hostname
        except Exception:  # noqa: BLE001
            pass
        return "postgres", f"Base persistante PostgreSQL ({host}) — comptes conservés après déploiement."
    return "sqlite", (
        "SQLite local (data/users.db) — réservé au développement. "
        "En production, ajoutez DATABASE_URL (PostgreSQL) dans le fichier .env."
    )


def database_connection_hint(exc: BaseException) -> str:
    """User-facing hint from a PostgreSQL connection failure."""
    message = str(exc).lower()
    hints = [
        "Vérifiez DATABASE_URL et DATABASE_PASSWORD dans le fichier .env, puis redémarrez (docker compose up -d).",
    ]
    if "password" in message or "authentication" in message:
        hints.append(
            "Mot de passe incorrect : il doit être identique à POSTGRES_PASSWORD du conteneur db, "
            "et se trouver dans DATABASE_PASSWORD."
        )
        hints.append(
            "Si le mot de passe contient @ # ! % etc., utilisez DATABASE_PASSWORD séparément "
            "(sans l'encoder) ou encodez-le dans l'URL."
        )
    if "ssl" in message or "certificate" in message:
        hints.append(
            "Problème SSL : pour le PostgreSQL du docker-compose, mettez DATABASE_SSLMODE=disable ; "
            "pour une base distante, DATABASE_SSLMODE=require."
        )
    if "timeout" in message or "could not translate host" in message or "name or service not known" in message:
        hints.append(
            "Hôte injoignable : dans docker-compose l'hôte est « db » ; "
            "vérifiez que le conteneur db tourne (docker compose ps)."
        )
    if "placeholder" in message or "your-password" in message:
        hints.append("Remplacez [YOUR-PASSWORD] par le vrai mot de passe PostgreSQL.")
    if "prepared statement" in message:
        hints.append(
            "Un pooler PgBouncer en mode transaction (port 6543) refuse les requêtes préparées. "
            "Connectez-vous directement à PostgreSQL (port 5432)."
        )
    if "ipv4" in message or "ipv6" in message:
        hints.append(
            "URL mal formée : mettez DATABASE_URL entre guillemets et utilisez DATABASE_PASSWORD "
            "si le mot de passe contient @ ou d'autres caractères spéciaux."
        )
        hints.append(
            "Exemple : DATABASE_URL sans mot de passe dans l'URL + DATABASE_PASSWORD séparé."
        )
    return "\n".join(f"- {hint}" for hint in hints)


_PG_CONNECTION_ERROR_MARKERS = (
    "connection refused",
    "could not connect",
    "server closed the connection",
    "ssl connection has been closed",
    "connection already closed",
    "connection not open",
    "timeout expired",
    "could not translate host",
    "name or service not known",
    "no route to host",
    "network is unreachable",
    "connection reset",
    "eof detected",
)


def uses_transaction_pooler(url: str = "") -> bool:
    """True when each connection must be closed after use.

    That is PgBouncer transaction mode on port 6543, or ``DATABASE_POOL_MODE=transaction``.
    Session pooler and direct connections on 5432 otherwise reuse the TCP connection.
    """
    if database_pool_mode() == "transaction":
        return True
    return _port(url or _database_url) == 6543


@lru_cache(maxsize=16)
def _port(url: str) -> int:
    return int(urlparse(url).port or 5432)


def uses_connection_pool() -> bool:
    return database_pool_mode() == "pool" and not uses_transaction_pooler(_database_url)


def is_postgres_connection_error(exc: BaseException) -> bool:
    """Transport/auth failures only — not SQL errors or missing tables."""
    if isinstance(exc, DatabaseConfigError):
        return False
    try:
        from psycopg import InterfaceError, OperationalError
    except ImportError:
        InterfaceError = ()  # type: ignore[assignment,misc]
        OperationalError = ()  # type: ignore[assignment,misc]
    if isinstance(exc, (OperationalError, InterfaceError)):
        return True
    message = str(exc).lower()
    return any(marker in message for marker in _PG_CONNECTION_ERROR_MARKERS)


def postgres_client_connect_kwargs() -> dict[str, Any]:
    """psycopg client options. Prepared statements break PgBouncer transaction mode.

    ``prepare_threshold=0`` means “prepare on the first query”. Use ``None`` to
    disable named statements entirely (required for Supabase port 6543).
    """
    return {"autocommit": False, "prepare_threshold": None}


def postgres_connect_kwargs(url: str) -> dict[str, Any]:
    """Build psycopg connection parameters."""
    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    host = parsed.hostname
    if not host:
        raise DatabaseConfigError("Hôte PostgreSQL manquant dans DATABASE_URL.")

    password = unquote(parsed.password or "")
    if not password:
        raise DatabaseConfigError(
            "Mot de passe PostgreSQL manquant. Ajoutez DATABASE_PASSWORD dans le fichier .env."
        )

    sslmode = (query.get("sslmode") or [os.getenv("DATABASE_SSLMODE", "").strip().lower() or "prefer"])[0]
    return {
        "host": host,
        "port": parsed.port or 5432,
        "user": unquote(parsed.username or "postgres"),
        "password": password,
        "dbname": (parsed.path or "/postgres").lstrip("/") or "postgres",
        "sslmode": sslmode,
        "connect_timeout": 20,
        "keepalives": 1,
        "keepalives_idle": 30,
        "keepalives_interval": 10,
        "keepalives_count": 3,
    }


def postgres_conninfo(url: str) -> str:
    """Build a libpq conninfo string with proper escaping (handles @ in passwords)."""
    import psycopg

    params = postgres_connect_kwargs(url)
    return psycopg.conninfo.make_conninfo(**params)


def postgres_connection_summary(url: str) -> str:
    """Safe one-line summary for error messages (no password)."""
    try:
        params = postgres_connect_kwargs(url)
        return (
            f"hôte={params['host']} port={params['port']} "
            f"user={params['user']} db={params['dbname']}"
        )
    except Exception as exc:  # noqa: BLE001
        return f"URL illisible ({exc})"


def adapt_sql(sql: str) -> str:
    """Convert placeholders for the active backend."""
    if database_backend() == "postgres":
        return sql.replace("?", "%s")
    return sql


def like_words(query: str) -> list[str]:
    """One pattern per word of a search, for ``LOWER(...) LIKE ? ESCAPE '!'``."""
    words = query.replace("\x00", "").lower().split()[:8]
    return ["%" + re.sub(r"([!%_])", r"!\1", word) + "%" for word in words]


def is_unique_violation(exc: BaseException) -> bool:
    if isinstance(exc, sqlite3.IntegrityError):
        return True
    try:
        from psycopg.errors import UniqueViolation

        return isinstance(exc, UniqueViolation)
    except ImportError:
        return False


def existing_columns(conn: Any, table: str = "users") -> set[str]:
    if database_backend() == "postgres":
        rows = conn.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
            """,
            (table,),
        ).fetchall()
        return {row["column_name"] for row in rows}

    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _is_prepared_statement_conflict(exc: BaseException) -> bool:
    message = str(exc).lower()
    return "prepared statement" in message and (
        "already exists" in message or "does not exist" in message
    )


def _disable_prepared_statements(conn: Any) -> None:
    """Force-disable psycopg named statements even if connect() ignored the kwarg."""
    with suppress(Exception):
        conn.prepare_threshold = None


def _pg_nest_depth() -> int:
    return int(getattr(_pg_local, "depth", 0) or 0)


def _acquire_postgres_connection(row_factory: Any) -> Any:
    """Open a Postgres connection, retrying once on a dead socket."""
    import psycopg

    existing = getattr(_pg_local, "conn", None)
    alive = existing is not None and not getattr(existing, "closed", True)
    if alive and (_pg_nest_depth() > 0 or not uses_transaction_pooler(_database_url)):
        return existing
    if existing is not None:
        _close_postgres_connection()
    if uses_connection_pool():
        pooled = _take_pooled_connection()
        if pooled is not None:
            _pg_local.conn = pooled
            return pooled

    conninfo = postgres_conninfo(_database_url)
    client_kwargs = postgres_client_connect_kwargs()
    last_exc: BaseException | None = None
    for _attempt in range(2):
        try:
            try:
                conn = psycopg.connect(conninfo, row_factory=row_factory, **client_kwargs)
            except TypeError:
                conn = psycopg.connect(conninfo, row_factory=row_factory)
            _disable_prepared_statements(conn)
            _pg_local.conn = conn
            return conn
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            _close_postgres_connection()
            if not is_postgres_connection_error(exc):
                raise
    assert last_exc is not None
    raise last_exc


def _postgres_connection_failure(exc: BaseException) -> RuntimeError:
    summary = postgres_connection_summary(_database_url)
    detail = str(exc).strip() or type(exc).__name__
    return RuntimeError(
        f"Connexion PostgreSQL impossible ({summary}).\n"
        f"{detail}\n"
        + database_connection_hint(exc)
    )


def format_database_exception(exc: BaseException) -> str:
    """Include the underlying driver error so the UI does not hide it."""
    parts = [str(exc).strip() or type(exc).__name__]
    cause = exc.__cause__
    if cause is not None:
        text = str(cause).strip()
        if text and text not in parts[0]:
            parts.append(text)
    return "\n".join(parts)


def lock_schema_changes(conn: Any) -> None:
    """One process at a time creates the tables: the containers all start together.

    ``CREATE TABLE IF NOT EXISTS`` fails in PostgreSQL when two processes run it at once.
    The lock is released at the end of the transaction.
    """
    if database_backend() == "postgres":
        conn.execute(f"SELECT pg_advisory_xact_lock({_SCHEMA_LOCK_ID})")


@contextmanager
def connect() -> Iterator[Any]:
    """Yield a DB connection for the configured backend."""
    ensure_configured()
    if database_backend() == "postgres":
        from psycopg.rows import dict_row

        depth = int(getattr(_pg_local, "depth", 0) or 0)
        turn = depth == 0 and uses_connection_pool() and _pool_turns.acquire(timeout=_POOL_MAX_WAIT_SECONDS)
        try:
            if depth > 0:
                conn = getattr(_pg_local, "conn", None)
                if conn is None or getattr(conn, "closed", True):
                    raise RuntimeError("the connection is closed")
            else:
                conn = _acquire_postgres_connection(dict_row)
        except DatabaseConfigError:
            _close_postgres_connection()
            if turn:
                _pool_turns.release()
            raise
        except Exception as exc:  # noqa: BLE001
            _close_postgres_connection()
            if turn:
                _pool_turns.release()
            if is_postgres_connection_error(exc):
                raise _postgres_connection_failure(exc) from exc
            raise

        _pg_local.depth = int(getattr(_pg_local, "depth", 0) or 0) + 1
        try:
            yield conn
            if int(getattr(_pg_local, "depth", 0) or 0) == 1:
                conn.commit()
        except Exception:
            if int(getattr(_pg_local, "depth", 0) or 0) == 1:
                with suppress(Exception):
                    conn.rollback()
                _close_postgres_connection()
            raise
        finally:
            _pg_local.depth = max(0, int(getattr(_pg_local, "depth", 0) or 0) - 1)
            if int(getattr(_pg_local, "depth", 0) or 0) == 0:
                if uses_transaction_pooler(_database_url):
                    _close_postgres_connection()
                elif uses_connection_pool():
                    _release_pooled_connection()
                if turn:
                    _pool_turns.release()
    else:
        SQLITE_PATH.parent.mkdir(parents=True, exist_ok=True)
        path = str(SQLITE_PATH)
        conn = getattr(_sqlite_local, "conn", None)
        if conn is None or getattr(_sqlite_local, "path", None) != path:
            if conn is not None:
                with suppress(Exception):
                    conn.close()
            conn = sqlite3.connect(path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            _sqlite_local.conn = conn
            _sqlite_local.path = path
        try:
            yield conn
            conn.commit()
        except Exception:
            with suppress(Exception):
                conn.rollback()
            raise
