"""Offers collected in advance (``scripts/collect_offers.py``), so an analysis reads them at once.

Only two sources are kept, because their terms allow it: the official France
Travail API, whose offers may be reused and republished without the contact
details, and the public career boards of ``company_boards``. The terms of
Careerjet forbid building an offer database and those of Adzuna and Jooble do not
allow it clearly: these engines are always asked live.

A *source* is one board, or one France Travail search. Each collection replaces
the offers of the source, so a closed offer disappears with the next one. An
analysis uses a source only while it is fresh and asks the site itself otherwise.
Reading never raises: without the store the search is only slower.
"""

from __future__ import annotations

import hashlib
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from constants import (
    OFFER_STORE_BROWSE_ROWS,
    OFFER_STORE_FRESH_HOURS,
    OFFER_STORE_MAX_SEARCHES,
    OFFER_STORE_PREVIEW_ROWS,
    OFFER_STORE_UNUSED_SEARCH_DAYS,
)
from database import adapt_sql, connect, database_backend, existing_columns
from observability import get_logger
from services.accessibility import says_accessible

logger = get_logger(__name__)

BOARD = "board"
SEARCH = "search"
_CHUNK = 400
_JOB_FIELDS = ("title", "company", "location", "url", "contract_type", "source", "published_at")
_LIST_COLUMNS = ", ".join(f"o.{name}" for name in (*_JOB_FIELDS, "country", "area", "details_url", "accessible"))


def ensure_offer_tables(conn: Any) -> None:
    for sql in (
        """
        CREATE TABLE IF NOT EXISTS offer_sources (
            source_key TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            query TEXT NOT NULL,
            last_used_at TEXT NOT NULL,
            collected_at TEXT NOT NULL DEFAULT '',
            complete INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS job_offers (
            offer_key TEXT PRIMARY KEY,
            content_hash TEXT NOT NULL,
            title TEXT NOT NULL,
            title_words TEXT NOT NULL,
            company TEXT NOT NULL,
            location TEXT NOT NULL,
            country TEXT NOT NULL,
            area TEXT NOT NULL,
            contract_type TEXT NOT NULL,
            source TEXT NOT NULL,
            url TEXT NOT NULL,
            details_url TEXT NOT NULL,
            published_at TEXT NOT NULL,
            description TEXT NOT NULL,
            accessible INTEGER NOT NULL DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS offer_links (
            source_key TEXT NOT NULL,
            offer_key TEXT NOT NULL,
            PRIMARY KEY (source_key, offer_key)
        )
        """,
        "CREATE INDEX IF NOT EXISTS offer_links_offer_idx ON offer_links (offer_key)",
        # Last try of each board and of France Travail, kept when the offers are gone.
        """
        CREATE TABLE IF NOT EXISTS offer_collections (
            name TEXT PRIMARY KEY,
            tried_at TEXT NOT NULL,
            succeeded_at TEXT NOT NULL DEFAULT '',
            failing_since TEXT NOT NULL DEFAULT '',
            error TEXT NOT NULL DEFAULT ''
        )
        """,
    ):
        conn.execute(sql)
    if "accessible" not in existing_columns(conn, "job_offers"):
        guard = "IF NOT EXISTS " if database_backend() == "postgres" else ""
        conn.execute(f"ALTER TABLE job_offers ADD COLUMN {guard}accessible INTEGER NOT NULL DEFAULT 0")


def store_enabled() -> bool:
    return os.getenv("OFFER_STORE_ENABLED", "1").strip().lower() not in ("0", "false", "no")


def _iso(moment: datetime) -> str:
    return moment.replace(microsecond=0).isoformat()


def _ago(**delta: float) -> str:
    return _iso(datetime.now(timezone.utc) - timedelta(**delta))


def _marks(values: Any) -> str:
    return ", ".join("?" for _ in values)


def _offer_key(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:40]


def _area_of(job: dict[str, Any]) -> str:
    """Department of an offer in France, empty when it has several or does not tell."""
    from offer_places import french_departments

    if job.get("_area"):
        return str(job["_area"])
    if str(job.get("_country") or "").upper() not in ("", "FR"):
        return ""
    found = french_departments(str(job.get("location") or ""))
    return next(iter(found)) if len(found) == 1 else ""


def _offer_row(job: dict[str, Any]) -> tuple[Any, ...]:
    from job_providers import plain_words
    from persistence import _db_text

    values = {name: _db_text(job.get(name) or "") for name in _JOB_FIELDS}
    row = (
        values["title"],
        plain_words(values["title"]),
        values["company"],
        values["location"],
        _db_text(job.get("_country") or "").upper(),
        _db_text(_area_of(job)),
        values["contract_type"],
        values["source"],
        values["url"],
        _db_text(job.get("_details_url") or ""),
        values["published_at"],
        _db_text(job.get("description") or ""),
    )
    # Its text says that disabled people are welcome, or its site does.
    accessible = int(bool(job.get("_accessible")) or says_accessible(row[0], row[-1]))
    digest = hashlib.sha256("\x1f".join((*row, str(accessible))).encode("utf-8")).hexdigest()[:40]
    return (_offer_key(values["url"]), digest, *row, accessible)


def _job(row: Any) -> dict[str, Any]:
    job = {name: row[name] for name in _JOB_FIELDS}
    if str(job["published_at"]).isdigit():  # Lever dates its offers in milliseconds
        job["published_at"] = int(job["published_at"])
    job["description"] = row["description"] if "description" in row.keys() else ""
    job["_country"] = row["country"]
    job["_area"] = row["area"]
    job["_details_url"] = row["details_url"]
    job["_accessible"] = bool(row["accessible"])
    return job


# --- Collection -----------------------------------------------------------------


def replace_offers(
    source_key: str, kind: str, query: str, jobs: list[dict[str, Any]], *, complete: bool = True
) -> int:
    """The offers of a source, exactly as it shows them now."""
    from persistence import init_persistence_tables

    init_persistence_tables()
    rows = {row[0]: row for row in (_offer_row(job) for job in jobs if job.get("url"))}
    now = _iso(datetime.now(timezone.utc))
    with connect() as conn:
        known = {
            str(row["offer_key"])
            for row in conn.execute(
                adapt_sql("SELECT offer_key FROM offer_links WHERE source_key = ?"), (source_key,)
            ).fetchall()
        }
        cursor = conn.cursor()
        if rows:
            # Unchanged offers are not rewritten: most of them, at each collection.
            cursor.executemany(
                adapt_sql(
                    f"""
                    INSERT INTO job_offers (
                        offer_key, content_hash, title, title_words, company, location, country,
                        area, contract_type, source, url, details_url, published_at, description, accessible
                    ) VALUES ({_marks(range(15))})
                    ON CONFLICT (offer_key) DO UPDATE SET
                        content_hash = excluded.content_hash, title = excluded.title,
                        title_words = excluded.title_words, company = excluded.company,
                        location = excluded.location, country = excluded.country,
                        area = excluded.area, contract_type = excluded.contract_type,
                        source = excluded.source, url = excluded.url,
                        details_url = excluded.details_url,
                        published_at = excluded.published_at, description = excluded.description,
                        accessible = excluded.accessible
                    WHERE job_offers.content_hash <> excluded.content_hash
                    """
                ),
                [rows[key] for key in sorted(rows)],
            )
        links = "INSERT INTO offer_links (source_key, offer_key) VALUES (?, ?)"
        gone = "DELETE FROM offer_links WHERE source_key = ? AND offer_key = ?"
        for sql, keys in ((links, rows.keys() - known), (gone, known - rows.keys())):
            if keys:
                cursor.executemany(adapt_sql(sql), [(source_key, key) for key in sorted(keys)])
        conn.execute(
            adapt_sql(
                """
                INSERT INTO offer_sources (source_key, kind, query, last_used_at, collected_at, complete)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (source_key) DO UPDATE SET
                    collected_at = excluded.collected_at, complete = excluded.complete
                """
            ),
            (source_key, kind, query, now, now, int(complete)),
        )
    return len(rows)


def collected_since(hours: float) -> set[str]:
    """Sources collected less than ``hours`` ago."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql("SELECT source_key FROM offer_sources WHERE collected_at >= ?"),
            (_ago(hours=hours),),
        ).fetchall()
    return {str(row["source_key"]) for row in rows}


def searches_to_collect() -> list[tuple[str, str]]:
    """(source, query) of the searches candidates use, the latest used first."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT source_key, query FROM offer_sources WHERE kind = ?
                ORDER BY last_used_at DESC, source_key LIMIT ?
                """
            ),
            (SEARCH, OFFER_STORE_MAX_SEARCHES),
        ).fetchall()
    return [(str(row["source_key"]), str(row["query"])) for row in rows]


def record_collection(name: str, error: str = "") -> None:
    """How the last try went, for the administrators."""
    now = _iso(datetime.now(timezone.utc))
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                INSERT INTO offer_collections (name, tried_at, succeeded_at, failing_since, error)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (name) DO UPDATE SET
                    tried_at = excluded.tried_at,
                    error = excluded.error,
                    succeeded_at = CASE WHEN excluded.error = '' THEN excluded.succeeded_at
                                        ELSE offer_collections.succeeded_at END,
                    failing_since = CASE WHEN excluded.error = '' THEN ''
                                         WHEN offer_collections.failing_since <> '' THEN offer_collections.failing_since
                                         ELSE excluded.failing_since END
                """
            ),
            (name, now, "" if error else now, now if error else "", error[:300]),
        )


def collections() -> dict[str, dict[str, str]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM offer_collections").fetchall()
    return {str(row["name"]): dict(row) for row in rows}


def offers_by_country() -> dict[str, int]:
    with connect() as conn:
        rows = conn.execute("SELECT country, COUNT(*) AS n FROM job_offers GROUP BY country").fetchall()
    return {str(row["country"]): int(row["n"]) for row in rows}


def sources_by_kind(kind: str) -> dict[str, dict[str, Any]]:
    """Number of offers and last collection of each source."""
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                """
                SELECT s.source_key, s.collected_at, COUNT(l.offer_key) AS offers
                FROM offer_sources s LEFT JOIN offer_links l ON l.source_key = s.source_key
                WHERE s.kind = ? GROUP BY s.source_key, s.collected_at
                """
            ),
            (kind,),
        ).fetchall()
    return {
        str(row["source_key"]): {"collected_at": row["collected_at"], "offers": int(row["offers"])} for row in rows
    }


def count_search_offers() -> int:
    """Offers of France Travail, once each: several searches may find the same one."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql(
                """
                SELECT COUNT(DISTINCT l.offer_key) AS n FROM offer_links l
                JOIN offer_sources s ON s.source_key = l.source_key WHERE s.kind = ?
                """
            ),
            (SEARCH,),
        ).fetchone()
    return int(row["n"])


def count_offers() -> int:
    with connect() as conn:
        return int(conn.execute("SELECT COUNT(*) AS n FROM job_offers").fetchone()["n"])


def forget_source(source_key: str) -> None:
    """A source taken away: ``purge_offers`` then drops the offers nothing else shows."""
    with connect() as conn:
        for sql in (
            "DELETE FROM offer_links WHERE source_key = ?",
            "DELETE FROM offer_sources WHERE source_key = ?",
            "DELETE FROM offer_collections WHERE name = ?",
        ):
            conn.execute(adapt_sql(sql), (source_key,))
    purge_offers()


def purge_offers() -> int:
    """Drop sources no longer collected or used, then the offers no source shows any more."""
    with connect() as conn:
        conn.execute(
            adapt_sql(
                """
                DELETE FROM offer_sources
                WHERE (kind = ? AND last_used_at < ?)
                   OR (kind = ? AND collected_at < ?)
                """
            ),
            (SEARCH, _ago(days=OFFER_STORE_UNUSED_SEARCH_DAYS), BOARD, _ago(hours=OFFER_STORE_FRESH_HOURS)),
        )
        # A search that could not be collected again keeps its place, not its offers.
        conn.execute(
            adapt_sql(
                """
                DELETE FROM offer_links WHERE source_key NOT IN (
                    SELECT source_key FROM offer_sources WHERE collected_at >= ?
                )
                """
            ),
            (_ago(hours=OFFER_STORE_FRESH_HOURS),),
        )
        return int(
            conn.execute(
                """
                DELETE FROM job_offers WHERE NOT EXISTS (
                    SELECT 1 FROM offer_links l WHERE l.offer_key = job_offers.offer_key
                )
                """
            ).rowcount
        )


# --- Reading, during an analysis --------------------------------------------------


def register_search(source_key: str, query: str) -> None:
    """Have this search collected from now on. Never raises."""
    if not store_enabled():
        return
    now = _iso(datetime.now(timezone.utc))
    try:
        with connect() as conn:
            conn.execute(
                adapt_sql(
                    """
                    INSERT INTO offer_sources (source_key, kind, query, last_used_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT (source_key) DO UPDATE SET last_used_at = excluded.last_used_at
                    WHERE offer_sources.last_used_at < ?
                    """
                ),
                (source_key, SEARCH, query, now, _ago(hours=1)),
            )
    except Exception:  # noqa: BLE001
        logger.warning("Search not registered for collection", exc_info=True)


def stored_boards(
    source_keys: list[str], title_words: list[str], country_codes: list[str]
) -> dict[str, list[dict[str, Any]]]:
    """Offers of each fresh board whose title holds one of the words, without their text.

    A board missing from the answer has to be read on its site.
    """
    if not store_enabled() or not source_keys:
        return {}
    clauses, params = [], []
    if title_words:
        clauses.append("(" + " OR ".join("o.title_words LIKE ?" for _ in title_words) + ")")
        params.extend(f"%{word}%" for word in title_words)
    if country_codes:
        clauses.append(f"o.country IN ('', {_marks(country_codes)})")
        params.extend(code.upper() for code in country_codes)
    where = "".join(f" AND {clause}" for clause in clauses)
    try:
        with connect() as conn:
            fresh = [
                str(row["source_key"])
                for row in conn.execute(
                    adapt_sql(
                        f"""
                        SELECT source_key FROM offer_sources
                        WHERE collected_at >= ? AND source_key IN ({_marks(source_keys)})
                        """
                    ),
                    (_ago(hours=OFFER_STORE_FRESH_HOURS), *source_keys),
                ).fetchall()
            ]
            if not fresh:
                return {}
            rows = conn.execute(
                adapt_sql(
                    f"""
                    SELECT l.source_key, {_LIST_COLUMNS}
                    FROM offer_links l JOIN job_offers o ON o.offer_key = l.offer_key
                    WHERE l.source_key IN ({_marks(fresh)}){where}
                    """
                ),
                (*fresh, *params),
            ).fetchall()
    except Exception:  # noqa: BLE001
        logger.warning("Stored boards not read", exc_info=True)
        return {}
    boards: dict[str, list[dict[str, Any]]] = {key: [] for key in fresh}
    for row in rows:
        boards[str(row["source_key"])].append(_job(row))
    return boards


def stored_search(
    source_key: str, areas: list[str], contract_type: str, limit: int
) -> list[dict[str, Any]] | None:
    """Newest offers of a collected search, or None when the site has to be asked."""
    if not store_enabled():
        return None
    clauses, params = [], []
    if areas:
        clauses.append(f"o.area IN ({_marks(areas)})")
        params.extend(areas)
    if contract_type:
        clauses.append("o.contract_type = ?")
        params.append(contract_type)
    where = "".join(f" AND {clause}" for clause in clauses)
    try:
        with connect() as conn:
            source = conn.execute(
                adapt_sql(
                    "SELECT complete FROM offer_sources WHERE source_key = ? AND collected_at >= ?"
                ),
                (source_key, _ago(hours=OFFER_STORE_FRESH_HOURS)),
            ).fetchone()
            # Of a very common title only the newest offers are kept: too few for one area.
            if not source or (clauses and not source["complete"]):
                return None
            rows = conn.execute(
                adapt_sql(
                    f"""
                    SELECT {_LIST_COLUMNS}, o.description
                    FROM offer_links l JOIN job_offers o ON o.offer_key = l.offer_key
                    WHERE l.source_key = ?{where}
                    ORDER BY o.published_at DESC LIMIT ?
                    """
                ),
                (source_key, *params, limit),
            ).fetchall()
    except Exception:  # noqa: BLE001
        logger.warning("Stored search not read", exc_info=True)
        return None
    return [_job(row) for row in rows]


# Large on purpose: job_filters.infer_job_contract has the last word.
_WORK_STUDY_WORDS = ("altern", "apprent", "professionnalisation", "work study")
_INTERNSHIP_WORDS = ("stage", "stagiaire", "internship")
_WORDS_ABROAD = (
    "azubi", "auszubild", "ausbildung", "lehrstelle", "lehrling", "lernende", "duale", "apprend", "aprendiz",
    "formacion dual", "leerwerk", "larling", "lærling",
    "praktik", "tirocin", "becari", "practicas", "estagi",
)  # fmt: skip


def _offers_of_contract(words: tuple[str, ...], country: str = "FR") -> list[dict[str, Any]]:
    """Offers in one country of every fresh source whose title or contract holds one of the words, without their text."""
    if not store_enabled():
        return []
    named = " OR ".join("o.title_words LIKE ? OR LOWER(o.contract_type) LIKE ?" for _ in words)
    try:
        with connect() as conn:
            rows = conn.execute(
                adapt_sql(
                    f"""
                    SELECT {_LIST_COLUMNS} FROM job_offers o
                    WHERE o.country = ? AND ({named}) AND EXISTS (
                        SELECT 1 FROM offer_links l
                        JOIN offer_sources s ON s.source_key = l.source_key
                        WHERE l.offer_key = o.offer_key AND s.collected_at >= ?
                    )
                    """
                ),
                (
                    country,
                    *(f"%{word}%" for word in words for _ in range(2)),
                    _ago(hours=OFFER_STORE_FRESH_HOURS),
                ),
            ).fetchall()
    except Exception:  # noqa: BLE001
        logger.warning("Stored offers of a contract not read", exc_info=True)
        return []
    return [_job(row) for row in rows]


def work_study_offers() -> list[dict[str, Any]]:
    """Offers that seem to be work-study."""
    return _offers_of_contract(_WORK_STUDY_WORDS)


def student_contract_offers(country: str = "FR") -> list[dict[str, Any]]:
    """Offers that seem to be work-study or internships."""
    abroad = () if country == "FR" else _WORDS_ABROAD
    return _offers_of_contract(_WORK_STUDY_WORDS + _INTERNSHIP_WORDS + abroad, country)


def offers_named(words: list[tuple[str, ...]], company: str = "", *, accessible: bool = False) -> list[dict[str, Any]]:
    """Newest offers of every fresh source whose title holds each word, or a synonym, without their text."""
    if not store_enabled() or not (words or company or accessible):
        return []
    clauses = ["(" + " OR ".join("o.title_words LIKE ?" for _ in names) + ")" for names in words]
    params = [f"%{name}%" for names in words for name in names]
    if company:
        clauses.append("LOWER(o.company) LIKE ?")
        params.append(f"%{company}%")
    if accessible:
        clauses.append("o.accessible = 1")
    try:
        with connect() as conn:
            rows = conn.execute(
                adapt_sql(
                    f"""
                    SELECT {_LIST_COLUMNS} FROM job_offers o
                    WHERE {" AND ".join(clauses)} AND EXISTS (
                        SELECT 1 FROM offer_links l
                        JOIN offer_sources s ON s.source_key = l.source_key
                        WHERE l.offer_key = o.offer_key AND s.collected_at >= ?
                    )
                    ORDER BY o.published_at DESC LIMIT ?
                    """
                ),
                (*params, _ago(hours=OFFER_STORE_FRESH_HOURS), OFFER_STORE_BROWSE_ROWS),
            ).fetchall()
    except Exception:  # noqa: BLE001
        logger.warning("Stored offers not read", exc_info=True)
        return []
    return [_job(row) for row in rows]


def find_offers(
    words: list[tuple[str, ...]], country_codes: list[str], areas: list[str]
) -> list[dict[str, Any]]:
    """Offers of every fresh source whose title holds at least half of the words.

    Each word comes with its synonyms. ``areas`` are French departments.
    """
    if not store_enabled() or not words:
        return []
    found = " + ".join(
        "(CASE WHEN " + " OR ".join("o.title_words LIKE ?" for _ in names) + " THEN 1 ELSE 0 END)"
        for names in words
    )
    patterns = [f"%{name}%" for names in words for name in names]
    clauses, params = [], []
    if country_codes:
        clauses.append(f"o.country IN ('', {_marks(country_codes)})")
        params.extend(code.upper() for code in country_codes)
    if areas:
        clauses.append(f"o.area IN ('', {_marks(areas)})")
        params.extend(areas)
    where = "".join(f" AND {clause}" for clause in clauses)
    try:
        with connect() as conn:
            rows = conn.execute(
                adapt_sql(
                    f"""
                    SELECT * FROM (
                        SELECT {_LIST_COLUMNS}, o.description, {found} AS words_found
                        FROM job_offers o
                        WHERE EXISTS (
                            SELECT 1 FROM offer_links l
                            JOIN offer_sources s ON s.source_key = l.source_key
                            WHERE l.offer_key = o.offer_key AND s.collected_at >= ?
                        ){where}
                    ) AS offers
                    WHERE words_found >= ?
                    ORDER BY words_found DESC, published_at DESC LIMIT ?
                    """
                ),
                (
                    *patterns,
                    _ago(hours=OFFER_STORE_FRESH_HOURS),
                    *params,
                    (len(words) + 1) // 2,
                    OFFER_STORE_PREVIEW_ROWS,
                ),
            ).fetchall()
    except Exception:  # noqa: BLE001
        logger.warning("Stored offers not read", exc_info=True)
        return []
    return [_job(row) for row in rows]


def stored_offer(url: str) -> dict[str, Any] | None:
    """One offer with its text, by its address. Never raises."""
    if not store_enabled() or not url:
        return None
    try:
        with connect() as conn:
            row = conn.execute(
                adapt_sql(f"SELECT {_LIST_COLUMNS}, o.description FROM job_offers o WHERE o.offer_key = ?"),
                (_offer_key(url),),
            ).fetchone()
    except Exception:  # noqa: BLE001
        logger.warning("Stored offer not read", exc_info=True)
        return None
    return _job(row) if row else None


def stored_offers(urls: list[str]) -> list[dict[str, Any]]:
    """Those still online among these addresses, without their text. Never raises."""
    if not store_enabled() or not urls:
        return []
    keys = [_offer_key(url) for url in urls]
    try:
        with connect() as conn:
            rows = conn.execute(
                adapt_sql(
                    f"""
                    SELECT {_LIST_COLUMNS} FROM job_offers o
                    WHERE o.offer_key IN ({_marks(keys)}) AND EXISTS (
                        SELECT 1 FROM offer_links l
                        JOIN offer_sources s ON s.source_key = l.source_key
                        WHERE l.offer_key = o.offer_key AND s.collected_at >= ?
                    )
                    """
                ),
                (*keys, _ago(hours=OFFER_STORE_FRESH_HOURS)),
            ).fetchall()
    except Exception:  # noqa: BLE001
        logger.warning("Stored offers not read", exc_info=True)
        return []
    return [_job(row) for row in rows]


def offer_texts(urls: list[str]) -> dict[str, str]:
    """Texts already known, by address of the offer. Never raises."""
    if not store_enabled() or not urls:
        return {}
    keys = [_offer_key(url) for url in urls]
    texts: dict[str, str] = {}
    try:
        with connect() as conn:
            for start in range(0, len(keys), _CHUNK):
                chunk = keys[start : start + _CHUNK]
                rows = conn.execute(
                    adapt_sql(
                        f"""
                        SELECT url, description FROM job_offers
                        WHERE description <> '' AND offer_key IN ({_marks(chunk)})
                        """
                    ),
                    tuple(chunk),
                ).fetchall()
                texts.update((str(row["url"]), str(row["description"])) for row in rows)
    except Exception:  # noqa: BLE001
        logger.warning("Offer texts not read", exc_info=True)
    return texts


def keep_offer_texts(texts: dict[str, str]) -> None:
    """Remember texts read on the site, for the next candidates. Never raises."""
    from persistence import _db_text

    rows = sorted((_offer_key(url), _db_text(text)) for url, text in texts.items() if text)
    if not store_enabled() or not rows:
        return
    try:
        with connect() as conn:
            conn.cursor().executemany(
                adapt_sql("UPDATE job_offers SET description = ? WHERE offer_key = ?"),
                [(text, key) for key, text in rows],
            )
    except Exception:  # noqa: BLE001
        logger.warning("Offer texts not kept", exc_info=True)
