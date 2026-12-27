"""Candidates that companies can find, ready to be compared, kept in memory between two searches.

Reading and preparing every CV takes most of the time of a search. Here only the
profiles and CVs that changed since the last search are read again. Who is visible is asked to the
database each time: a candidate who hides their profile disappears at once.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Any

from auth import _USER_SELECT_SQL, _row_to_user
from database import adapt_sql, connect, database_backend
from persistence import _json_loads
from services.ats_match import build_candidate, refused_wishes

# About 15 kB each, in every process of the API. Past this number, the others are read at each search.
MAX_KEPT = 10_000
# Someone who left or hid their profile does not stay in memory longer.
KEPT_SECONDS = 3600.0
# Rows read from the database at once.
_BATCH = 200
# "last_login_at" changes without any effect on the comparison.
_USER_COLUMNS = [name.strip() for name in _USER_SELECT_SQL.split(",")]
_COMPARED = [name for name in _USER_COLUMNS if name != "last_login_at"]


@dataclass
class _Kept:
    version: tuple[str, int]
    used_at: float
    user: dict[str, Any]
    candidate: dict[str, Any] | None = None  # without it, the CV was not needed yet


_lock = threading.Lock()
_kept: dict[int, _Kept] = {}


def clear_candidate_index() -> None:
    with _lock:
        _kept.clear()


def _version_sql() -> str:
    """One text that changes with the profile or the current CV."""
    parts = [f"COALESCE(CAST(u.{name} AS TEXT), '')" for name in _COMPARED]
    parts += [f"COALESCE(CAST(d.{name} AS TEXT), '')" for name in ("id", "uploaded_at", "criteria_json")]
    text = " || '|' || ".join(parts)
    return f"md5({text})" if database_backend() == "postgres" else text


def active_cvs(user_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Text and criteria of the current CV of each candidate."""
    if not user_ids:
        return {}
    marks = ", ".join("?" for _ in user_ids)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT user_id, extracted_text, criteria_json FROM cv_documents
                WHERE is_active = 1 AND user_id IN ({marks}) ORDER BY id
                """
            ),
            tuple(user_ids),
        ).fetchall()
    return {
        int(row["user_id"]): {
            "extracted_text": row["extracted_text"],
            "criteria": _json_loads(row["criteria_json"], {}),
        }
        for row in rows
    }


def _users(user_ids: list[int]) -> dict[int, dict[str, Any]]:
    marks = ", ".join("?" for _ in user_ids)
    with connect() as conn:
        rows = conn.execute(
            adapt_sql(f"SELECT {_USER_SELECT_SQL} FROM users WHERE id IN ({marks})"), tuple(user_ids)
        ).fetchall()
    return {int(row["id"]): _row_to_user(row) for row in rows}


def _forget_unused(now: float) -> None:
    with _lock:
        for user_id in [key for key, kept in _kept.items() if now - kept.used_at > KEPT_SECONDS]:
            del _kept[user_id]


def visible_rows(company_id: int, *, available_only: bool = False) -> list[Any]:
    """Those who agreed to be found. Read once, they serve for several offers: see ``visible_candidates``."""
    with connect() as conn:
        return conn.execute(
            adapt_sql(
                f"""
                SELECT u.id, k.id AS conversation_id, {_version_sql()} AS version
                FROM users u
                LEFT JOIN company_conversations k ON k.user_id = u.id AND k.company_id = ?
                LEFT JOIN cv_documents d ON d.id = (
                    SELECT MAX(c.id) FROM cv_documents c WHERE c.user_id = u.id AND c.is_active = 1
                )
                WHERE u.visible_to_companies = 1 AND u.account_type = 'candidate' AND u.email_verified = 1
                    AND u.blocked_at = ''
                    AND u.search_status {"= 'available'" if available_only else "<> 'closed'"}
                    AND COALESCE(k.blocked, 0) = 0
                ORDER BY u.id
                """
            ),
            (int(company_id),),
        ).fetchall()


def visible_candidates(
    company_id: int, criteria: dict[str, Any], rows: list[Any] | None = None
) -> Iterator[tuple[dict[str, Any], int | None]]:
    """(candidate, conversation) of those who agreed to be found and whose wishes fit the criteria."""
    if rows is None:
        rows = visible_rows(company_id, available_only=bool(criteria.get("available_only")))
    now, today = time.monotonic(), date.today()
    _forget_unused(now)
    # Years of experience are counted up to the current month.
    month = today.year * 12 + today.month
    for start in range(0, len(rows), _BATCH):
        yield from _prepared(rows[start : start + _BATCH], criteria, month, now)


def _prepared(
    rows: list[Any], criteria: dict[str, Any], month: int, now: float
) -> Iterator[tuple[dict[str, Any], int | None]]:
    found: dict[int, _Kept] = {}
    for row in rows:
        known = _kept.get(int(row["id"]))
        if known and known.version == (row["version"], month):
            known.used_at = now
            found[int(row["id"])] = known
    changed = [row for row in rows if int(row["id"]) not in found]
    if changed:
        users = _users([int(row["id"]) for row in changed])
        for row in changed:
            user_id = int(row["id"])
            if user_id not in users:  # deleted meanwhile
                continue
            found[user_id] = _Kept((row["version"], month), now, users[user_id])
            with _lock:
                if user_id in _kept or len(_kept) < MAX_KEPT:
                    _kept[user_id] = found[user_id]
    suited = [
        (found[int(row["id"])], row["conversation_id"])
        for row in rows
        if int(row["id"]) in found and not refused_wishes(criteria, found[int(row["id"])].user)
    ]
    cvs = active_cvs([int(kept.user["id"]) for kept, _ in suited if kept.candidate is None])
    for kept, conversation_id in suited:
        if kept.candidate is None:
            kept.candidate = build_candidate(kept.user, cvs.get(int(kept.user["id"])))
        yield kept.candidate, conversation_id
