"""Administration: registered accounts, token usage, and platform statistics."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from auth import (
    _USER_SELECT_SQL,
    _row_to_user,
    delete_user_account,
    get_user_by_id,
    init_db,
    user_is_admin,
)
from config import get_admin_accounts
from constants import CANDIDATES_PER_PAGE
from database import adapt_sql, connect, like_words
from email_service import email_configured
from job_filters import wanted_contracts
from persistence import NOT_TRACKED, SCORED_RESULTS, _sql_json_text, init_persistence_tables
from services.admin_events import admin_activity_payload, list_admin_events
from services.companies import list_companies
from services.reports import list_reports
from services.llm_usage import ensure_llm_usage_table
from services.recommendations import recommenders
from services.schools import list_schools
from services.help_desk import figures as help_desk_figures
from services.support import admin_support_conversations, admin_support_unread

_APPLIED_STATUSES = ("applied", "interview", "offer")
_STATUS_LABELS = {
    "new": "Nouveau",
    "saved": "Sauvegardé",
    "applied": "Candidaté",
    "interview": "Entretien",
    "offer": "Offre",
    "rejected": "Refusé",
    "archived": "Pas intéressé",
}
_SCORE_BANDS = (
    ("high", "Fort · 75–100", 75, 100),
    ("mid", "Correct · 50–74", 50, 74),
    ("low", "Faible · 0–49", 0, 49),
)

ACTIVE_USER_DAYS = 30
SERIES_DAYS = 30
ADMIN_INDEX_PATH = Path(__file__).resolve().parents[1] / "admin" / "static" / "index.html"
_ADMIN_TEMPLATE: str | None = None


def _parse_iso(value: str) -> datetime | None:
    text = (value or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _is_recent(value: str, *, days: int = ACTIVE_USER_DAYS) -> bool:
    dt = _parse_iso(value)
    if dt is None:
        return False
    return datetime.now(timezone.utc) - dt <= timedelta(days=days)


def _scalar(row: Any, key: str, default: int = 0) -> int:
    if row is None:
        return default
    try:
        value = row[key]
    except Exception:  # noqa: BLE001
        try:
            value = row[0]
        except Exception:  # noqa: BLE001
            return default
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return default


def count_admins() -> int:
    return len(get_admin_accounts())


def list_candidates(query: str = "", *, blocked_only: bool = False, page: int = 1) -> dict[str, Any]:
    """One page of candidates, the latest first. The search reads every account, not only the page."""
    init_db()
    ensure_llm_usage_table()
    conditions, values = ["u.account_type = 'candidate'"], []
    for word in like_words(query):
        conditions.append(
            "LOWER(u.full_name || ' ' || u.email || ' ' || u.target_job_title || ' ' || u.phone || ' ' || u.country"
            " || ' ' || u.selected_countries) LIKE ? ESCAPE '!'"
        )
        values.append(word)
    if blocked_only:
        conditions.append("u.blocked_at <> ''")
    where = " AND ".join(conditions)
    columns = ", ".join(f"u.{name.strip()}" for name in _USER_SELECT_SQL.split(","))
    with connect() as conn:
        counts = conn.execute(
            "SELECT COUNT(*) AS n FROM users WHERE account_type = 'candidate' AND blocked_at <> ''"
        ).fetchone()
        found = conn.execute(adapt_sql(f"SELECT COUNT(*) AS n FROM users u WHERE {where}"), tuple(values)).fetchone()
        total = _scalar(found, "n")
        pages = max(1, -(-total // CANDIDATES_PER_PAGE))
        page = min(max(1, page), pages)
        rows = conn.execute(
            adapt_sql(
                f"""
                SELECT {columns}, u.blocked_at,
                    (SELECT COUNT(*) FROM two_factor f WHERE f.user_id = u.id AND f.enabled = 1) AS two_factor,
                    (SELECT COALESCE(SUM(l.total_tokens), 0) FROM llm_usage l WHERE l.user_id = u.id) AS tokens_consumed,
                    (SELECT COUNT(*) FROM analyses a WHERE a.user_id = u.id AND {NOT_TRACKED}) AS analyses_count
                FROM users u
                WHERE {where}
                ORDER BY u.created_at DESC, u.id DESC
                LIMIT ? OFFSET ?
                """
            ),
            (*values, CANDIDATES_PER_PAGE, (page - 1) * CANDIDATES_PER_PAGE),
        ).fetchall()
    admins = {email for email, _password in get_admin_accounts()}
    users: list[dict[str, Any]] = []
    for row in rows:
        user = _row_to_user(row, include_created=True)
        user["is_admin"] = str(user.get("email") or "").strip().lower() in admins
        user["tokens_consumed"] = _scalar(row, "tokens_consumed")
        user["analyses_count"] = _scalar(row, "analyses_count")
        user["is_active"] = _is_recent(user.get("last_login_at") or "") or _is_recent(
            user.get("created_at") or ""
        )
        users.append(public_user_record(user))
    return {
        "users": users, "total": total, "page": page, "pages": pages, "per_page": CANDIDATES_PER_PAGE,
        "blocked": _scalar(counts, "n"),
    }


def _candidate_totals() -> dict[str, int]:
    since = (datetime.now(timezone.utc) - timedelta(days=ACTIVE_USER_DAYS)).isoformat()
    with connect() as conn:
        users = conn.execute(
            adapt_sql(
                """
                SELECT COUNT(*) AS total,
                    SUM(CASE WHEN last_login_at >= ? OR created_at >= ? THEN 1 ELSE 0 END) AS active
                FROM users WHERE account_type = 'candidate'
                """
            ),
            (since, since),
        ).fetchone()
        tokens = conn.execute(
            """
            SELECT COALESCE(SUM(l.total_tokens), 0) AS n
            FROM llm_usage l JOIN users u ON u.id = l.user_id WHERE u.account_type = 'candidate'
            """
        ).fetchone()
    return {"total": _scalar(users, "total"), "active": _scalar(users, "active"), "tokens": _scalar(tokens, "n")}


def _tokens_by_user() -> list[dict[str, Any]]:
    """The candidates who used the most tokens."""
    ensure_llm_usage_table()
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT u.full_name, u.email, SUM(l.total_tokens) AS n
            FROM llm_usage l JOIN users u ON u.id = l.user_id
            WHERE u.account_type = 'candidate'
            GROUP BY u.id, u.full_name, u.email
            HAVING SUM(l.total_tokens) > 0
            ORDER BY n DESC LIMIT 12
            """
        ).fetchall()
    return [{"name": row["full_name"] or row["email"], "tokens": _scalar(row, "n")} for row in rows]


def public_user_record(user: dict[str, Any]) -> dict[str, Any]:
    """Safe payload for the admin UI (no secrets)."""
    countries = user.get("selected_countries") or []
    cities = user.get("selected_cities") or []
    return {
        "id": int(user["id"]),
        "full_name": user.get("full_name") or "",
        "email": user.get("email") or "",
        "phone": user.get("phone") or "",
        "created_at": user.get("created_at") or "",
        "last_login_at": user.get("last_login_at") or "",
        "is_admin": bool(user.get("is_admin")),
        "is_active": bool(user.get("is_active")),
        "blocked_at": user.get("blocked_at") or "",
        "two_factor": bool(user.get("two_factor")),
        "target_job_title": user.get("target_job_title") or "",
        "contract_type": " / ".join(wanted_contracts(user)) if user.get("contract_type") else "",
        "experience_level": user.get("experience_level") or "",
        "country": user.get("country") or "",
        "countries": list(countries),
        "cities": list(cities),
        "preferred_language": user.get("preferred_language") or "fr",
        "tokens_consumed": int(user.get("tokens_consumed") or 0),
        "analyses_count": int(user.get("analyses_count") or 0),
    }


def admin_delete_user(actor: dict[str, Any] | int, target_id: int) -> tuple[bool, str]:
    """Delete a registered user from the admin space."""
    if isinstance(actor, int):
        return False, "Accès réservé aux administrateurs."
    if not user_is_admin(actor):
        return False, "Accès réservé aux administrateurs."
    actor_id = int(actor.get("id") or 0)
    if actor_id and actor_id == int(target_id):
        return False, "Vous ne pouvez pas supprimer votre propre compte depuis l'administration."
    target = get_user_by_id(int(target_id))
    if not target:
        return False, "Utilisateur introuvable."
    return delete_user_account(int(target_id))


def _day_counts(sql: str) -> dict[str, int]:
    with connect() as conn:
        rows = conn.execute(adapt_sql(sql)).fetchall()
    counts: dict[str, int] = {}
    for row in rows:
        day = str(row["day"] or "")[:10]
        if day:
            counts[day] = _scalar(row, "n")
    return counts


def _fill_series(counts: dict[str, int], *, days: int = SERIES_DAYS) -> list[dict[str, Any]]:
    today = datetime.now(timezone.utc).date()
    series: list[dict[str, Any]] = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        key = day.isoformat()
        series.append(
            {
                "date": key,
                "label": day.strftime("%d/%m"),
                "value": int(counts.get(key, 0)),
            }
        )
    return series


def _round_score(value: Any) -> float:
    try:
        return round(float(value or 0), 1)
    except (TypeError, ValueError):
        return 0.0


def _pct(part: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round((part / total) * 100, 1)


def analysis_insights() -> dict[str, Any]:
    """Matching quality, recent runs and top job results for the admin board."""
    init_persistence_tables()
    title_sql = _sql_json_text("ar.job_json", "title")
    company_sql = _sql_json_text("ar.job_json", "company")
    location_sql = _sql_json_text("ar.job_json", "location")
    applied_placeholders = ", ".join("?" for _ in _APPLIED_STATUSES)

    with connect() as conn:
        totals = conn.execute(
            adapt_sql(
                f"""
                SELECT SUM(CASE WHEN {SCORED_RESULTS} THEN 1 ELSE 0 END) AS matches,
                       COALESCE(AVG(CASE WHEN {SCORED_RESULTS} THEN score END), 0) AS avg_score,
                       SUM(CASE WHEN score >= 75 THEN 1 ELSE 0 END) AS high_matches,
                       SUM(CASE WHEN application_status IN ({applied_placeholders}) THEN 1 ELSE 0 END) AS applied
                FROM analysis_results
                """
            ),
            _APPLIED_STATUSES,
        ).fetchone()
        band_rows = conn.execute(
            adapt_sql(
                f"""
                SELECT CASE
                         WHEN score >= 75 THEN 'high'
                         WHEN score >= 50 THEN 'mid'
                         ELSE 'low'
                       END AS band,
                       COUNT(*) AS n
                FROM analysis_results
                WHERE {SCORED_RESULTS}
                GROUP BY 1
                """
            )
        ).fetchall()
        status_rows = conn.execute(
            adapt_sql(
                """
                SELECT application_status AS status, COUNT(*) AS n
                FROM analysis_results
                GROUP BY 1
                ORDER BY n DESC
                """
            )
        ).fetchall()
        quality_rows = conn.execute(
            adapt_sql(
                f"""
                SELECT substr(a.created_at, 1, 10) AS day,
                       COALESCE(AVG(ar.score), 0) AS avg_score,
                       COUNT(ar.id) AS n
                FROM analysis_results ar
                JOIN analyses a ON a.id = ar.analysis_id
                WHERE {NOT_TRACKED}
                GROUP BY 1
                """
            )
        ).fetchall()
        recent_rows = conn.execute(
            adapt_sql(
                f"""
                SELECT a.id, a.created_at, a.target_job_title, a.jobs_found, a.job_provider,
                       u.full_name, u.email,
                       COUNT(ar.id) AS matches,
                       COALESCE(AVG(ar.score), 0) AS avg_score,
                       COALESCE(MAX(ar.score), 0) AS max_score,
                       SUM(CASE WHEN ar.score >= 75 THEN 1 ELSE 0 END) AS high_matches
                FROM analyses a
                JOIN users u ON u.id = a.user_id
                LEFT JOIN analysis_results ar ON ar.analysis_id = a.id
                WHERE {NOT_TRACKED}
                GROUP BY a.id, a.created_at, a.target_job_title, a.jobs_found, a.job_provider,
                         u.full_name, u.email
                ORDER BY a.created_at DESC, a.id DESC
                LIMIT 8
                """
            )
        ).fetchall()
        top_rows = conn.execute(
            adapt_sql(
                f"""
                SELECT ar.id AS result_id, ar.score, ar.application_status,
                       a.created_at, a.target_job_title,
                       u.full_name, u.email,
                       {title_sql} AS job_title,
                       {company_sql} AS job_company,
                       {location_sql} AS job_location
                FROM analysis_results ar
                JOIN analyses a ON a.id = ar.analysis_id
                JOIN users u ON u.id = ar.user_id
                WHERE {NOT_TRACKED}
                ORDER BY ar.score DESC, a.created_at DESC, ar.id DESC
                LIMIT 8
                """
            )
        ).fetchall()
        title_rows = conn.execute(
            adapt_sql(
                f"""
                SELECT a.target_job_title AS title,
                       COUNT(DISTINCT a.id) AS runs,
                       COUNT(ar.id) AS matches,
                       COALESCE(AVG(ar.score), 0) AS avg_score
                FROM analyses a
                LEFT JOIN analysis_results ar ON ar.analysis_id = a.id
                WHERE TRIM(COALESCE(a.target_job_title, '')) != '' AND {NOT_TRACKED}
                GROUP BY 1
                ORDER BY runs DESC, avg_score DESC
                LIMIT 5
                """
            )
        ).fetchall()

    matches_total = _scalar(totals, "matches")
    high_matches = _scalar(totals, "high_matches")
    applied_total = _scalar(totals, "applied")
    avg_score = _round_score(totals["avg_score"] if totals is not None else 0)
    band_counts = {str(row["band"] or ""): _scalar(row, "n") for row in band_rows}
    quality_avgs = {str(row["day"] or "")[:10]: _round_score(row["avg_score"]) for row in quality_rows}
    quality_counts = {str(row["day"] or "")[:10]: _scalar(row, "n") for row in quality_rows}
    quality_series = []
    today = datetime.now(timezone.utc).date()
    for offset in range(SERIES_DAYS - 1, -1, -1):
        day = today - timedelta(days=offset)
        key = day.isoformat()
        quality_series.append(
            {
                "date": key,
                "label": day.strftime("%d/%m"),
                "value": quality_avgs.get(key, 0.0),
                "matches": quality_counts.get(key, 0),
            }
        )

    return {
        "kpis": {
            "matches_total": matches_total,
            "avg_score": avg_score,
            "high_matches": high_matches,
            "high_rate": _pct(high_matches, matches_total),
            "applied_total": applied_total,
            "applied_rate": _pct(applied_total, matches_total),
        },
        "score_bands": [
            {
                "key": key,
                "label": label,
                "count": int(band_counts.get(key, 0)),
                "pct": _pct(int(band_counts.get(key, 0)), matches_total),
            }
            for key, label, _lo, _hi in _SCORE_BANDS
        ],
        "status_mix": [
            {
                "status": str(row["status"] or "new"),
                "label": _STATUS_LABELS.get(str(row["status"] or "new"), str(row["status"] or "new")),
                "count": _scalar(row, "n"),
            }
            for row in status_rows
        ],
        "quality": quality_series,
        "recent_runs": [
            {
                "id": int(row["id"]),
                "created_at": str(row["created_at"] or ""),
                "full_name": str(row["full_name"] or ""),
                "email": str(row["email"] or ""),
                "target_job_title": str(row["target_job_title"] or ""),
                "jobs_found": _scalar(row, "jobs_found"),
                "matches": _scalar(row, "matches"),
                "avg_score": _round_score(row["avg_score"]),
                "max_score": _scalar(row, "max_score"),
                "high_matches": _scalar(row, "high_matches"),
                "job_provider": str(row["job_provider"] or ""),
            }
            for row in recent_rows
        ],
        "top_matches": [
            {
                "result_id": int(row["result_id"]),
                "score": _scalar(row, "score"),
                "status": str(row["application_status"] or "new"),
                "created_at": str(row["created_at"] or ""),
                "full_name": str(row["full_name"] or ""),
                "email": str(row["email"] or ""),
                "target_job_title": str(row["target_job_title"] or ""),
                "job_title": str(row["job_title"] or ""),
                "company": str(row["job_company"] or ""),
                "location": str(row["job_location"] or ""),
            }
            for row in top_rows
        ],
        "by_title": [
            {
                "title": str(row["title"] or ""),
                "runs": _scalar(row, "runs"),
                "matches": _scalar(row, "matches"),
                "avg_score": _round_score(row["avg_score"]),
            }
            for row in title_rows
        ],
    }


def analysis_queue_snapshot() -> dict[str, Any]:
    """Live analysis tickets for the admin operations board."""
    init_persistence_tables()
    with connect() as conn:
        status_rows = conn.execute(
            adapt_sql(
                """
                SELECT status, COUNT(*) AS n
                FROM analysis_jobs
                GROUP BY status
                """
            )
        ).fetchall()
        failed_rows = conn.execute(
            adapt_sql(
                """
                SELECT j.id, j.created_at, j.finished_at, j.error_message, j.analysis_depth,
                       j.job_provider, j.user_id, u.full_name, u.email
                FROM analysis_jobs j
                LEFT JOIN users u ON u.id = j.user_id
                WHERE j.status = 'failed'
                ORDER BY COALESCE(j.finished_at, j.created_at) DESC, j.id DESC
                LIMIT 8
                """
            )
        ).fetchall()
        active_rows = conn.execute(
            adapt_sql(
                """
                SELECT j.id, j.status, j.created_at, j.progress_percent, j.progress_label,
                       j.analysis_depth, j.job_provider, j.user_id, u.full_name, u.email
                FROM analysis_jobs j
                LEFT JOIN users u ON u.id = j.user_id
                WHERE j.status IN ('queued', 'running')
                ORDER BY j.id DESC
                LIMIT 8
                """
            )
        ).fetchall()
    counts = {str(row["status"] or ""): _scalar(row, "n") for row in status_rows}
    return {
        "queued": int(counts.get("queued") or 0),
        "running": int(counts.get("running") or 0),
        "failed": int(counts.get("failed") or 0),
        "completed": int(counts.get("completed") or 0),
        "active": [
            {
                "id": int(row["id"]),
                "status": str(row["status"] or ""),
                "created_at": str(row["created_at"] or ""),
                "progress_percent": _scalar(row, "progress_percent"),
                "progress_label": str(row["progress_label"] or ""),
                "analysis_depth": str(row["analysis_depth"] or ""),
                "job_provider": str(row["job_provider"] or ""),
                "user_id": int(row["user_id"] or 0),
                "full_name": str(row["full_name"] or ""),
                "email": str(row["email"] or ""),
            }
            for row in active_rows
        ],
        "recent_failures": [
            {
                "id": int(row["id"]),
                "created_at": str(row["finished_at"] or row["created_at"] or ""),
                "error_message": str(row["error_message"] or ""),
                "analysis_depth": str(row["analysis_depth"] or ""),
                "job_provider": str(row["job_provider"] or ""),
                "user_id": int(row["user_id"] or 0),
                "full_name": str(row["full_name"] or ""),
                "email": str(row["email"] or ""),
            }
            for row in failed_rows
        ],
    }


def analysis_queue_counts() -> dict[str, int]:
    """Analyses waiting and running right now."""
    init_persistence_tables()
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT status, COUNT(*) AS n
            FROM analysis_jobs
            WHERE status IN ('queued', 'running')
            GROUP BY status
            """
        ).fetchall()
    counts = {str(row["status"]): _scalar(row, "n") for row in rows}
    return {"queued": counts.get("queued", 0), "running": counts.get("running", 0)}


def platform_overview(*, include_support: bool = True) -> dict[str, Any]:
    """Failures, totals and AI tokens for the administration dashboard. Candidates: ``list_candidates``."""
    init_db()
    init_persistence_tables()
    ensure_llm_usage_table()
    candidates = _candidate_totals()
    activity = admin_activity_payload()
    queue = analysis_queue_counts()
    unread_alerts = int(activity.get("unread_alerts") or 0)

    tokens = _fill_series(
        _day_counts(
            """
            SELECT substr(created_at, 1, 10) AS day,
                   COALESCE(SUM(total_tokens), 0) AS n
            FROM llm_usage
            GROUP BY 1
            """
        )
    )

    with connect() as conn:
        provider_rows = conn.execute(
            adapt_sql(
                """
                SELECT provider, COALESCE(SUM(total_tokens), 0) AS n
                FROM llm_usage
                GROUP BY provider
                ORDER BY n DESC
                """
            )
        ).fetchall()
        call_row = conn.execute(
            adapt_sql("SELECT COUNT(*) AS n FROM llm_usage")
        ).fetchone()

    return {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "kpis": {
            "users_total": candidates["total"],
            "users_active": candidates["active"],
            "tokens_total": candidates["tokens"],
            "llm_calls": _scalar(call_row, "n"),
            "alerts_unread": unread_alerts,
        },
        "series": {"tokens": tokens},
        "queue": queue,
        "activity": activity,
        "tokens_by_provider": [
            {"provider": str(row["provider"] or "unknown"), "tokens": _scalar(row, "n")}
            for row in provider_rows
        ],
        "email_ready": email_configured(),
        "companies": list_companies(),
        "schools": list_schools(),
        "recommenders": recommenders(),
        "reports": list_reports(),
        "support": {
            "unread": admin_support_unread() if include_support else 0,
            "conversations": admin_support_conversations() if include_support else [],
            "to_do": help_desk_figures()["to_do"] if include_support else 0,
        },
    }


def platform_statistics() -> dict[str, Any]:
    """Detailed figures of the dashboard, computed only when the admin opens them."""
    init_db()
    return {
        "analysis": analysis_insights(),
        "queue": analysis_queue_snapshot(),
        "series": {
            "signups": _fill_series(
                _day_counts(
                    "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS n FROM users"
                    " WHERE account_type = 'candidate' GROUP BY 1"
                )
            ),
            "analyses": _fill_series(
                _day_counts(
                    "SELECT substr(created_at, 1, 10) AS day, COUNT(*) AS n FROM analyses a"
                    f" WHERE {NOT_TRACKED} GROUP BY 1"
                )
            ),
        },
        "tokens_by_user": _tokens_by_user(),
        "events": list_admin_events(limit=80),
    }


def dashboard_html(payload: dict[str, Any] | None = None, *, embedded: bool = False) -> str:
    """Return the admin SPA."""
    global _ADMIN_TEMPLATE
    if _ADMIN_TEMPLATE is None:
        _ADMIN_TEMPLATE = ADMIN_INDEX_PATH.read_text(encoding="utf-8")
    template = _ADMIN_TEMPLATE
    data = dict(payload or {})
    data["embedded"] = embedded
    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return template.replace("/*__ADMIN_PAYLOAD__*/", f"window.__DOWSONBOST_ADMIN__ = {blob};")
