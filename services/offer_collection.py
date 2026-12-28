"""Collect in advance the offers the analyses will need (see services/offer_store.py).

Each try is recorded, so that the administrators see what works and what does not.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any

from config import get_secret
from constants import OFFER_COLLECT_EVERY_HOURS, OFFER_STORE_MAX_OFFERS
from database import connect
from france_travail import collect_offers, search_key, search_words
from job_filters import enrich_search_query, parse_contracts, search_contracts
from job_providers import (
    has_official_france_travail,
    provider_secrets_from_getter,
    take_board_failure,
    whole_boards,
)
from observability import get_logger
from persistence import init_persistence_tables
from services.admin_events import record_collection_stopped
from services.career_sites import added_sources
from services.offer_store import (
    BOARD,
    SEARCH,
    collected_since,
    collections,
    count_offers,
    count_search_offers,
    offers_by_country,
    purge_offers,
    record_collection,
    register_search,
    replace_offers,
    searches_to_collect,
    sources_by_kind,
    store_enabled,
)
from world_geo import COUNTRY_CODE_TO_NAME

logger = get_logger(__name__)

# Few at a time: the server also runs the analyses, and the boards are public services.
BOARD_WORKERS = 2
FRANCE_TRAVAIL = "france_travail"
WORK_STUDY = "alternance"
# The scheduler itself, whatever it found.
PASS = "pass"
# A short cut of the service is not worth an e-mail.
HOURS_BEFORE_ALERT = 1
# The scheduler passes every 15 minutes.
HOURS_WITHOUT_PASS = 2


def _max_offers() -> int:
    try:
        return int(os.getenv("OFFER_STORE_MAX_OFFERS", "") or OFFER_STORE_MAX_OFFERS)
    except ValueError:
        return OFFER_STORE_MAX_OFFERS


def collect_board(source: str) -> None:
    """A career site just added, without waiting for the next pass."""
    if store_enabled():
        _collect_boards({board[0] for board in whole_boards() if board[0] != source})


def _collect_boards(recent: set[str]) -> int:
    due = [board for board in whole_boards() if board[0] not in recent]

    def _collect(board) -> int:
        source, company, fetch = board
        take_board_failure()
        try:
            jobs = fetch()
            # No offer at all usually means that the board did not answer: what it
            # showed before is kept until it is too old.
            if jobs:
                replace_offers(source, BOARD, company, jobs)
                record_collection(source)
                return 1
            record_collection(source, take_board_failure() or "Aucune offre sur ce site.")
        except Exception as exc:  # noqa: BLE001 — one board must not stop the others
            logger.warning("Board of %s not collected", company, exc_info=True)
            record_collection(source, f"Lecture impossible ({type(exc).__name__}).")
        return 0

    with ThreadPoolExecutor(max_workers=BOARD_WORKERS) as executor:
        return sum(executor.map(_collect, due))


def _register_candidate_titles() -> None:
    """The title of every candidate, so that even a first analysis finds its offers ready."""
    with connect() as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT target_job_title, contract_type, other_contracts FROM users
            WHERE target_job_title <> '' AND country = 'France'
            """
        ).fetchall()
    for row in rows:
        profile = {
            "contract_type": row["contract_type"], "contract_types": parse_contracts(row["other_contracts"]),
        }
        for contract in search_contracts(profile):
            words = search_words(enrich_search_query(str(row["target_job_title"]), profile, contract), contract)
            if words:
                register_search(search_key(words), " ".join(words))


def _collect_searches(recent: set[str], client_id: str, client_secret: str) -> int:
    _register_candidate_titles()
    register_search(search_key([WORK_STUDY]), WORK_STUDY)  # for services/apprenticeships.py
    collected = 0
    for source, query in searches_to_collect():
        if source in recent:
            continue
        if count_offers() >= _max_offers():
            logger.warning("Offer store full: the searches used least are asked live")
            break
        try:
            jobs, complete = collect_offers(query.split(), client_id, client_secret)
        except Exception as exc:  # noqa: BLE001 — keys refused or service down: the next run tries again
            logger.warning("France Travail collection stopped", exc_info=True)
            reason = str(exc) if isinstance(exc, RuntimeError) else "Le service n'a pas répondu."
            record_collection(FRANCE_TRAVAIL, reason)
            _tell_if_stopped()
            break
        replace_offers(source, SEARCH, query, jobs, complete=complete)
        record_collection(FRANCE_TRAVAIL)
        collected += 1
    return collected


def _ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).replace(microsecond=0).isoformat()


def _tell_if_stopped() -> None:
    state = collections()[FRANCE_TRAVAIL]
    if state["failing_since"] <= _ago(HOURS_BEFORE_ALERT):
        record_collection_stopped(source="France Travail", reason=state["error"])


def run_due_offer_collection() -> dict[str, int]:
    """Collect every source older than ``OFFER_COLLECT_EVERY_HOURS``."""
    if not store_enabled():
        return {}
    init_persistence_tables()
    recent = collected_since(OFFER_COLLECT_EVERY_HOURS)
    counts = {"boards": _collect_boards(recent), "searches": 0}
    secrets = provider_secrets_from_getter(get_secret)
    if has_official_france_travail(secrets):
        counts["searches"] = _collect_searches(
            recent, secrets["france_travail_client_id"], secrets["france_travail_client_secret"]
        )
    counts["closed"] = purge_offers()
    counts["offers"] = count_offers()
    record_collection(PASS)
    return counts


def _state(tries: dict[str, dict[str, str]], name: str) -> dict[str, str]:
    state = tries.get(name) or {}
    return {key: str(state.get(key) or "") for key in ("succeeded_at", "failing_since", "error")}


def collection_report() -> dict[str, Any]:
    """What the administrators see: offers by country, last collections, failures."""
    init_persistence_tables()
    tries = collections()
    found = sources_by_kind(BOARD)
    added = added_sources()
    boards = [
        {"source": source, "added": source in added, "company": company, "offers": found.get(source, {}).get("offers", 0), **_state(tries, source)}
        for source, company, _fetch in whole_boards()
    ]
    boards.sort(key=lambda board: (not board["error"], -board["offers"], board["company"].lower()))
    countries = [
        {"name": COUNTRY_CODE_TO_NAME.get(code, code) or "Pays non précisé", "offers": count}
        for code, count in sorted(offers_by_country().items(), key=lambda item: -item[1])
    ]
    searches = sources_by_kind(SEARCH)
    last_pass = _state(tries, PASS)["succeeded_at"]
    return {
        "enabled": store_enabled(),
        "every_hours": OFFER_COLLECT_EVERY_HOURS,
        "offers": count_offers(),
        "last_pass_at": last_pass,
        "stopped": store_enabled() and last_pass < _ago(HOURS_WITHOUT_PASS),
        "collected_at": max((state["succeeded_at"] for name, state in tries.items() if name != PASS), default=""),
        "countries": countries,
        "france_travail": {
            "configured": has_official_france_travail(provider_secrets_from_getter(get_secret)),
            "offers": count_search_offers(),
            "searches": len(searches),
            **_state(tries, FRANCE_TRAVAIL),
        },
        "boards": boards,
    }
