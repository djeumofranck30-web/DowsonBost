"""Per-candidate store of AI answers, so the same question is never billed twice.

Running the search again with the same CV finds many offers that were already
scored. The CV profile, the search plan and each offer's score are kept for
``AI_CACHE_DAYS`` and reused as long as the CV, the target title and the offer
text are unchanged (they are all part of the key).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

from constants import AI_CACHE_DAYS
from database import adapt_sql, connect
from observability import get_logger
from persistence import _json_dumps, _json_loads, init_persistence_tables

logger = get_logger(__name__)

_LOOKUP_CHUNK = 200


def ai_cache_key(kind: str, *parts: Any) -> str:
    """Stable key. Bump the version inside ``kind`` when a prompt changes."""
    raw = json.dumps([kind, *parts], ensure_ascii=False, sort_keys=True, default=str)
    return f"{kind}:{hashlib.sha256(raw.encode('utf-8')).hexdigest()}"


def _cutoff_iso() -> str:
    limit = datetime.now(timezone.utc) - timedelta(days=AI_CACHE_DAYS)
    return limit.replace(microsecond=0).isoformat()


def load_ai_answers(user_id: int | None, keys: list[str]) -> dict[str, Any]:
    """Stored answers by key. Never raises: a miss only costs an AI call."""
    wanted = list(dict.fromkeys(key for key in keys if key))
    if not user_id or not wanted:
        return {}
    found: dict[str, Any] = {}
    try:
        init_persistence_tables()
        with connect() as conn:
            for start in range(0, len(wanted), _LOOKUP_CHUNK):
                chunk = wanted[start : start + _LOOKUP_CHUNK]
                marks = ", ".join("?" for _ in chunk)
                rows = conn.execute(
                    adapt_sql(
                        f"""
                        SELECT cache_key, payload_json FROM ai_cache
                        WHERE user_id = ? AND created_at >= ? AND cache_key IN ({marks})
                        """
                    ),
                    (int(user_id), _cutoff_iso(), *chunk),
                ).fetchall()
                for row in rows:
                    payload = _json_loads(row["payload_json"], None)
                    if payload:
                        found[str(row["cache_key"])] = payload
    except Exception:  # noqa: BLE001
        logger.warning("AI cache read failed", exc_info=True)
        return {}
    return found


def save_ai_answers(user_id: int | None, answers: dict[str, Any]) -> None:
    """Store answers and drop this candidate's expired ones. Never raises."""
    if not user_id or not answers:
        return
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    try:
        init_persistence_tables()
        with connect() as conn:
            cursor = conn.cursor()
            cursor.execute(
                adapt_sql("DELETE FROM ai_cache WHERE user_id = ? AND created_at < ?"),
                (int(user_id), _cutoff_iso()),
            )
            cursor.executemany(
                adapt_sql(
                    """
                    INSERT INTO ai_cache (user_id, cache_key, payload_json, created_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT (user_id, cache_key)
                    DO UPDATE SET payload_json = excluded.payload_json,
                                  created_at = excluded.created_at
                    """
                ),
                [(int(user_id), key, _json_dumps(value), now) for key, value in answers.items()],
            )
    except Exception:  # noqa: BLE001
        logger.warning("AI cache write failed", exc_info=True)
