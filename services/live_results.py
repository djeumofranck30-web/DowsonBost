"""Show the offers of an analysis before the AI has rated them.

The analysis is saved with status ``scoring`` as soon as a first ranking exists,
and its ticket in the queue points to it, so the interface can open it. Offers not
rated yet carry ``score_pending``; their score is 0, which lists them after the
others, in the order of the first ranking. Two writers can meet: the first ranking
(services/quick_ranking.py) and the analysis itself. Whoever links its analysis to
the ticket first wins; the analysis then completes that one.

What the candidate did meanwhile (status, notes, report opened) is never undone.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from database import adapt_sql, connect
from observability import get_logger
from persistence import (
    SeenOffers,
    _db_text,
    _json_dumps,
    _json_loads,
    _sql_json_text,
    delete_analysis,
    insert_analysis_results,
    job_offer_key,
    offers_set_aside,
    save_analysis,
    utc_now_iso,
)

logger = get_logger(__name__)

_UNTOUCHED = "application_status = 'new' AND notes = '' AND application_method IS NULL"
_EMAIL_FIELDS = ("recruiter_email", "recruiter_email_source", "recruiter_email_resolved")


def pending_match(cache_key: str) -> dict[str, Any]:
    return {
        "score_correspondance": 0,
        "score_pending": 1,
        "details_pending": True,
        "cache_key": cache_key,
    }


class LiveResults:
    """The analysis of one ticket, visible while it is being completed."""

    def __init__(self, job: dict[str, Any]) -> None:
        self._job_id = int(job.get("id") or 0)
        self._user_id = int(job["user_id"])
        self._depth = str(job.get("analysis_depth") or "standard")
        self._fingerprint = str(job.get("cv_fingerprint") or "")

    def set_aside(self) -> Callable[[dict[str, Any]], bool]:
        """Offers of the earlier analyses; this one may already show its first ranking."""
        return offers_set_aside(self._user_id, except_analysis=self._linked_analysis())

    def _linked_analysis(self) -> int:
        """The analysis this ticket points to, if it still exists."""
        with connect() as conn:
            row = conn.execute(
                adapt_sql(
                    """
                    SELECT a.id FROM analysis_jobs j JOIN analyses a ON a.id = j.analysis_id
                    WHERE j.id = ? AND a.status = 'scoring'
                    """
                ),
                (self._job_id,),
            ).fetchone()
        return int(row["id"]) if row else 0

    def open(self, analysis: dict[str, Any], candidates: list[dict[str, Any]]) -> bool:
        """Show these offers, unless the ticket already shows an analysis."""
        results = [{"job": job, "match": pending_match(self._cache_key(analysis, job))} for job in candidates]
        analysis_id = save_analysis(
            self._user_id,
            {**analysis, "results": results},
            cv_fingerprint=self._fingerprint,
            analysis_depth=self._depth,
            status="scoring",
        )
        with connect() as conn:
            linked = conn.execute(
                adapt_sql(
                    """
                    UPDATE analysis_jobs SET analysis_id = ?
                    WHERE id = ? AND analysis_id IS NULL AND status IN ('queued', 'running')
                    """
                ),
                (analysis_id, self._job_id),
            ).rowcount
        if not linked:
            delete_analysis(self._user_id, analysis_id)
        return bool(linked)

    @staticmethod
    def _cache_key(analysis: dict[str, Any], job: dict[str, Any]) -> str:
        from services.cv_analysis import match_cache_key

        return match_cache_key(
            str(analysis.get("cv_text") or ""),
            job,
            str(analysis.get("target_job_title") or ""),
            analysis.get("user_profile") or None,
        )

    def show(self, analysis: dict[str, Any], candidates: list[dict[str, Any]]) -> None:
        """The offers about to be rated. Never raises: they are saved again at the end."""
        try:
            analysis_id = self._linked_analysis()
            if not analysis_id:
                if self.open(analysis, candidates):
                    return
                analysis_id = self._linked_analysis()
            if analysis_id:
                results = [
                    {"job": job, "match": pending_match(self._cache_key(analysis, job))}
                    for job in candidates
                ]
                with connect() as conn:
                    self._keep_only(conn, analysis_id, results)
        except Exception:  # noqa: BLE001
            logger.warning("First ranking of job %s not shown", self._job_id, exc_info=True)

    def rate(self, results: list[dict[str, Any]]) -> None:
        """Scores as they arrive. Never raises: they are saved again at the end."""
        try:
            analysis_id = self._linked_analysis()
            if analysis_id:
                with connect() as conn:
                    self._save_scores(conn, analysis_id, results)
        except Exception:  # noqa: BLE001
            logger.warning("Scores of job %s not shown yet", self._job_id, exc_info=True)

    def finish(self, analysis: dict[str, Any]) -> int:
        """Save the finished analysis. Returns its id."""
        analysis_id = self._linked_analysis()
        if not analysis_id:
            return save_analysis(
                self._user_id,
                analysis,
                cv_fingerprint=self._fingerprint,
                analysis_depth=self._depth,
            )
        results = list(analysis.get("results") or [])
        now = utc_now_iso()
        with connect() as conn:
            self._keep_only(conn, analysis_id, results)
            self._save_scores(conn, analysis_id, results)
            conn.execute(
                adapt_sql(
                    """
                    UPDATE analyses SET
                        status = 'completed', created_at = ?, cv_text = ?, extraction_method = ?,
                        criteria_json = ?, search_plan_json = ?, filter_stats_json = ?,
                        jobs_found = ?, jobs_raw = ?, search_strategy = ?, search_query_used = ?
                    WHERE id = ?
                    """
                ),
                (
                    # The date of the summaries sent by e-mail: when the scores exist.
                    now,
                    _db_text(analysis.get("cv_text", "")),
                    _db_text(analysis.get("extraction_method", "native"), "native"),
                    _json_dumps(analysis.get("criteria", {})),
                    _json_dumps(analysis.get("search_plan", {})),
                    _json_dumps(analysis.get("filter_stats", {})),
                    int(analysis.get("jobs_found", 0)),
                    int(analysis.get("jobs_raw", 0)),
                    _db_text(analysis.get("search_strategy") or "") or None,
                    _db_text(analysis.get("search_query_used") or "") or None,
                    analysis_id,
                ),
            )
        analysis["analysis_id"] = analysis_id
        analysis["saved_at"] = now
        return analysis_id

    def discard(self) -> None:
        """The analysis failed or starts again: remove what was shown, except offers already used."""
        analysis_id = self._linked_analysis()
        if not analysis_id:
            return
        with connect() as conn:
            conn.execute(
                adapt_sql(f"DELETE FROM analysis_results WHERE analysis_id = ? AND {_UNTOUCHED}"),
                (analysis_id,),
            )
            left = conn.execute(
                adapt_sql("SELECT COUNT(*) AS n FROM analysis_results WHERE analysis_id = ?"),
                (analysis_id,),
            ).fetchone()["n"]
            if left:
                conn.execute(
                    adapt_sql("UPDATE analyses SET status = 'completed' WHERE id = ?"), (analysis_id,)
                )
            else:
                conn.execute(adapt_sql("DELETE FROM analyses WHERE id = ?"), (analysis_id,))
            conn.execute(
                adapt_sql("UPDATE analysis_jobs SET analysis_id = NULL WHERE id = ?"), (self._job_id,)
            )

    def _keep_only(self, conn: Any, analysis_id: int, results: list[dict[str, Any]]) -> None:
        """Remove the untouched offers that are not in ``results``, add or complete the others."""
        rows = conn.execute(
            adapt_sql(
                "SELECT id, job_key, job_json, match_json FROM analysis_results WHERE analysis_id = ?"
            ),
            (analysis_id,),
        ).fetchall()
        known = {str(row["job_key"]) for row in rows}
        wanted = {job_offer_key(entry["job"]): entry for entry in results}
        gone = sorted(known - wanted.keys())
        if gone:
            conn.cursor().executemany(
                adapt_sql(
                    f"""
                    DELETE FROM analysis_results
                    WHERE analysis_id = ? AND job_key = ? AND {_UNTOUCHED}
                    """
                ),
                [(analysis_id, key) for key in gone],
            )
        updates = []
        for row in rows:
            entry = wanted.get(str(row["job_key"]))
            if not entry:
                continue
            # The first ranking may not have had the whole text of the offer.
            shown = _json_loads(row["job_json"], {})
            job = {**entry["job"]}
            if shown.get("already_seen"):
                job["already_seen"] = shown["already_seen"]
            if shown.get("recruiter_email"):
                job.update({name: shown[name] for name in _EMAIL_FIELDS if name in shown})
            match = _json_loads(row["match_json"], {})
            if match.get("score_pending") and entry["match"].get("score_pending"):
                match = entry["match"]
            values = (_json_dumps(job), _json_dumps(match))
            if values != (row["job_json"], row["match_json"]):
                updates.append((*values, row["id"]))
        if updates:
            conn.cursor().executemany(
                adapt_sql("UPDATE analysis_results SET job_json = ?, match_json = ? WHERE id = ?"),
                updates,
            )
        missing = [entry for key, entry in wanted.items() if key not in known]
        if missing:
            insert_analysis_results(
                conn,
                self._user_id,
                analysis_id,
                missing,
                SeenOffers(self._user_id, except_analysis=analysis_id),
                SeenOffers(self._user_id, ("saved",)),
            )

    def _save_scores(self, conn: Any, analysis_id: int, results: list[dict[str, Any]]) -> None:
        pending = _sql_json_text("match_json", "score_pending")
        conn.cursor().executemany(
            adapt_sql(
                f"""
                UPDATE analysis_results SET match_json = ?, score = ?
                WHERE analysis_id = ? AND job_key = ? AND CAST({pending} AS TEXT) = '1'
                """
            ),
            [
                (
                    _json_dumps(entry["match"]),
                    int(entry["match"].get("score_correspondance", 0)),
                    analysis_id,
                    job_offer_key(entry["job"]),
                )
                for entry in results
            ],
        )


def analysis_status(user_id: int, analysis_id: int) -> str:
    """``scoring``, ``completed``, or empty when there is no such analysis."""
    with connect() as conn:
        row = conn.execute(
            adapt_sql("SELECT status FROM analyses WHERE id = ? AND user_id = ?"),
            (int(analysis_id), int(user_id)),
        ).fetchone()
    return str(row["status"]) if row else ""
